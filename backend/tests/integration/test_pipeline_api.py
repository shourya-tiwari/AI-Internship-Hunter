"""Integration tests for the pipeline control API."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.pipelines.discovery as discovery_module
import app.workers.tasks as tasks_module
from app.domains.companies.models import Company
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany
from app.pipelines.base import new_run
from app.pipelines.discovery import DISCOVERY_KIND
from app.pipelines.models import PipelineRun, RunStatus, RunTrigger
from app.workers.tasks import run_discovery_task

Headers = dict[str, str]


class _StubProvider(BaseProvider):
    key = "stub"
    kind = "ats"

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        yield RawCompany(
            name="Stub Co",
            domain="stub.ai",
            website="https://stub.ai",
            source_key="stub",
            external_id="stub",
            ai_domain_hints=["llm"],
        )


@pytest.fixture(autouse=True)
def _no_broker(monkeypatch: pytest.MonkeyPatch) -> list:
    """The endpoint must not hit a real Celery broker."""
    calls: list = []
    monkeypatch.setattr(run_discovery_task, "delay", lambda *a, **k: calls.append((a, k)))
    return calls


def test_trigger_discovery_returns_202_and_creates_run(
    client: TestClient, owner_headers: Headers, _no_broker: list
) -> None:
    resp = client.post("/api/v1/pipeline/stages/discovery:run", json={}, headers=owner_headers)
    assert resp.status_code == 202
    data = resp.json()["data"]
    assert data["kind"] == DISCOVERY_KIND
    assert data["status"] == "running"
    assert _no_broker and _no_broker[0][0][0] == data["run_id"]

    got = client.get(f"/api/v1/pipeline/runs/{data['run_id']}", headers=owner_headers)
    assert got.status_code == 200
    assert got.json()["data"]["trigger"] == "ui"


def test_service_token_trigger_is_recorded_as_n8n(
    client: TestClient, service_headers: Headers, _no_broker: list
) -> None:
    resp = client.post(
        "/api/v1/pipeline/stages/discovery:run",
        json={"correlation_id": "abc", "params": {"providers": ["greenhouse"]}},
        headers=service_headers,
    )
    assert resp.status_code == 202
    run_id = resp.json()["data"]["run_id"]
    run = client.get(f"/api/v1/pipeline/runs/{run_id}", headers=service_headers).json()["data"]
    assert run["trigger"] == "n8n"
    assert run["correlation_id"] == "abc"
    assert _no_broker[0][0][1] == ["greenhouse"]  # provider_keys forwarded


def test_unknown_stage_is_404(client: TestClient, owner_headers: Headers) -> None:
    resp = client.post("/api/v1/pipeline/stages/outreach-gen:run", json={}, headers=owner_headers)
    assert resp.status_code == 404


def test_runs_list_and_filter(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    for _ in range(3):
        new_run(db_session, kind=DISCOVERY_KIND, trigger=RunTrigger.CLI.value)
    db_session.flush()

    resp = client.get(
        "/api/v1/pipeline/runs?kind=daily_discovery&page_size=2", headers=owner_headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["meta"]["total"] == 3
    assert len(body["data"]) == 2


def test_cancel_run(client: TestClient, owner_headers: Headers, db_session: Session) -> None:
    run = new_run(db_session, kind=DISCOVERY_KIND, trigger=RunTrigger.UI.value)
    db_session.flush()
    resp = client.post(f"/api/v1/pipeline/runs/{run.id}/cancel", headers=owner_headers)
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "cancelled"


def test_get_missing_run_is_404(client: TestClient, owner_headers: Headers) -> None:
    resp = client.get(f"/api/v1/pipeline/runs/{uuid.uuid4()}", headers=owner_headers)
    assert resp.status_code == 404


def test_providers_list_and_patch(client: TestClient, owner_headers: Headers) -> None:
    listed = client.get("/api/v1/pipeline/providers", headers=owner_headers)
    assert listed.status_code == 200
    keys = {p["key"] for p in listed.json()["data"]}
    assert {"greenhouse", "lever", "ashby", "yc", "rss", "careers_page", "vc_portfolio"} <= keys

    gh = next(p for p in listed.json()["data"] if p["key"] == "greenhouse")
    assert gh["enabled"] is True
    assert gh["configured"] is False  # no boards configured

    patched = client.patch(
        "/api/v1/pipeline/providers/greenhouse",
        json={"config": {"boards": ["stripe"]}},
        headers=owner_headers,
    )
    assert patched.status_code == 200
    assert patched.json()["data"]["configured"] is True

    disabled = client.patch(
        "/api/v1/pipeline/providers/rss", json={"enabled": False}, headers=owner_headers
    )
    assert disabled.json()["data"]["enabled"] is False


def test_patch_unknown_provider_is_404(client: TestClient, owner_headers: Headers) -> None:
    resp = client.patch(
        "/api/v1/pipeline/providers/linkedin", json={"enabled": True}, headers=owner_headers
    )
    assert resp.status_code == 404


def test_requires_auth(client: TestClient) -> None:
    assert client.post("/api/v1/pipeline/stages/discovery:run", json={}).status_code == 401
    assert client.get("/api/v1/pipeline/runs").status_code == 401
    assert client.get("/api/v1/pipeline/providers").status_code == 401


def test_discovery_task_runs_the_pipeline(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Celery task, run eagerly against the test session, executes discovery."""
    from contextlib import contextmanager

    @contextmanager
    def _test_scope():
        yield db_session

    monkeypatch.setattr(tasks_module, "session_factory", _test_scope)
    monkeypatch.setattr(discovery_module, "enabled_providers", lambda *a, **k: [_StubProvider()])

    run = new_run(db_session, kind=DISCOVERY_KIND, trigger=RunTrigger.N8N.value)
    db_session.flush()

    result = tasks_module.run_discovery_task(str(run.id))

    assert result["ok"] is True
    assert result["stats"]["companies_new"] == 1
    refreshed = db_session.get(PipelineRun, run.id)
    assert refreshed is not None and refreshed.status == RunStatus.SUCCESS
    assert db_session.scalar(select(func.count()).select_from(Company)) == 1
