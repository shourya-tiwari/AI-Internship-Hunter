"""Integration tests for the research + ai-spend API."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domains.ai.models import LlmCall
from app.domains.research.models import CompanyResearch
from app.workers.tasks import run_research_task

Headers = dict[str, str]


@pytest.fixture(autouse=True)
def _no_broker(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    monkeypatch.setattr(run_research_task, "delay", lambda *a, **k: calls.append((a, k)))
    return calls


def _seed_research(session: Session, company_id: str, **kw: object) -> CompanyResearch:
    row = CompanyResearch(
        company_id=uuid.UUID(company_id),
        model="gpt-4o",
        prompt_version="research_v1",
        overview={"what_they_build": "stuff"},
        why_this_company={"bullets": ["b1"]},
        sources=[{"url": "https://x.ai", "title": "X", "used_for": "overview"}],
        generated_at=datetime.now(UTC),
        **kw,
    )
    session.add(row)
    session.flush()
    return row


def test_get_research_404_when_absent(
    client: TestClient, owner_headers: Headers, make_company
) -> None:
    company = make_company()
    resp = client.get(f"/api/v1/companies/{company['id']}/research", headers=owner_headers)
    assert resp.status_code == 404


def test_get_research_returns_current_and_history(
    client: TestClient, owner_headers: Headers, make_company, db_session: Session
) -> None:
    company = make_company()
    _seed_research(db_session, company["id"])

    current = client.get(f"/api/v1/companies/{company['id']}/research", headers=owner_headers)
    assert current.status_code == 200
    assert current.json()["data"]["overview"]["what_they_build"] == "stuff"

    history = client.get(
        f"/api/v1/companies/{company['id']}/research?history=true", headers=owner_headers
    )
    assert history.status_code == 200
    assert history.json()["data"] == []


def test_trigger_research_202_and_scoped_run(
    client: TestClient, owner_headers: Headers, make_company, _no_broker: list
) -> None:
    company = make_company()
    resp = client.post(f"/api/v1/companies/{company['id']}/research", headers=owner_headers)
    assert resp.status_code == 202
    assert resp.json()["data"]["kind"] == "research"
    # company id forwarded to the task
    assert _no_broker[0][0][1] == [company["id"]]


def test_trigger_research_409_when_fresh(
    client: TestClient, owner_headers: Headers, make_company, db_session: Session
) -> None:
    company = make_company()
    _seed_research(db_session, company["id"])

    fresh = client.post(f"/api/v1/companies/{company['id']}/research", headers=owner_headers)
    assert fresh.status_code == 409

    forced = client.post(
        f"/api/v1/companies/{company['id']}/research?force=true", headers=owner_headers
    )
    assert forced.status_code == 202


def test_trigger_research_unknown_company_404(client: TestClient, owner_headers: Headers) -> None:
    resp = client.post(f"/api/v1/companies/{uuid.uuid4()}/research", headers=owner_headers)
    assert resp.status_code == 404


def test_ai_spend_report(client: TestClient, owner_headers: Headers, db_session: Session) -> None:
    for i, (purpose, cost) in enumerate(
        [("research", 0.5), ("research", 0.25), ("why_company", 0.1)]
    ):
        db_session.add(
            LlmCall(
                purpose=purpose,
                model="gpt-4o",
                prompt_version="research_v1",
                cache_key=f"k{i}",
                cost_usd=cost,
                status="ok",
                created_at=datetime.now(UTC),
            )
        )
    db_session.flush()

    resp = client.get("/api/v1/analytics/ai-spend", headers=owner_headers)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["spent_usd"] == pytest.approx(0.85)
    assert data["budget_usd"] == 20
    assert data["calls"] == 3
    purposes = {row["purpose"]: row["cost_usd"] for row in data["by_purpose"]}
    assert purposes["research"] == pytest.approx(0.75)


def test_research_endpoints_require_auth(client: TestClient) -> None:
    assert client.get(f"/api/v1/companies/{uuid.uuid4()}/research").status_code == 401
    assert client.get("/api/v1/analytics/ai-spend").status_code == 401
