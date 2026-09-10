"""Integration tests for the /email-queue API (M6)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.email.models import EmailQueue
from app.domains.email.service import EmailQueueService
from app.domains.outreach.models import OutreachMessage
from app.workers.tasks import drain_email_queue

Headers = dict[str, str]


@pytest.fixture(autouse=True)
def _no_broker(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    monkeypatch.setattr(drain_email_queue, "delay", lambda *a, **k: calls.append((a, k)))
    return calls


def _enqueued(session: Session, **c_kw: object) -> EmailQueue:
    n = session.scalar(select(func.count()).select_from(Company)) or 0
    company = Company(name="Q", slug=f"q-{n}", domain="q.ai", status="ready")
    for k, v in c_kw.items():
        setattr(company, k, v)
    session.add(company)
    session.flush()
    contact = Contact(
        company_id=company.id,
        full_name="Q Contact",
        role_category="cto",
        is_decision_maker=True,
        email=f"c{n}@q.ai",
        email_status="verified",
    )
    session.add(contact)
    session.flush()
    msg = OutreachMessage(
        company_id=company.id,
        contact_id=contact.id,
        type="cold_email",
        channel="email",
        status="approved",
        subject="s",
        body="b",
    )
    session.add(msg)
    session.flush()
    return EmailQueueService(session).enqueue(msg)


def test_list_get_with_events(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    row = _enqueued(db_session)
    listed = client.get(
        "/api/v1/email-queue", headers=owner_headers, params={"status": "scheduled"}
    )
    assert listed.status_code == 200
    assert [r["id"] for r in listed.json()["data"]] == [str(row.id)]

    detail = client.get(f"/api/v1/email-queue/{row.id}", headers=owner_headers).json()["data"]
    assert detail["message"]["subject"] == "s"
    assert {e["type"] for e in detail["events"]} == {"queued", "scheduled"}


def test_status_summary(client: TestClient, owner_headers: Headers, db_session: Session) -> None:
    _enqueued(db_session)
    body = client.get("/api/v1/email-queue/status", headers=owner_headers).json()["data"]
    assert body["counts_by_status"].get("scheduled") == 1
    assert body["gmail_connected"] is False
    assert "daily_cap" in body and "within_window" in body


def test_pause_and_resume(client: TestClient, owner_headers: Headers, _no_broker: list) -> None:
    p = client.post("/api/v1/email-queue/pause", headers=owner_headers)
    assert p.status_code == 200 and p.json()["data"]["global_paused"] is True
    r = client.post("/api/v1/email-queue/resume", headers=owner_headers)
    assert r.status_code == 200 and r.json()["data"]["global_paused"] is False
    assert _no_broker  # resume nudges the dispatcher


def test_cancel_send_now_retry(
    client: TestClient, owner_headers: Headers, db_session: Session, _no_broker: list
) -> None:
    row = _enqueued(db_session)
    sn = client.post(f"/api/v1/email-queue/{row.id}/send-now", headers=owner_headers)
    assert sn.status_code == 200 and sn.json()["data"]["force_send"] is True
    assert _no_broker

    row.status = "failed"
    db_session.flush()
    rt = client.post(f"/api/v1/email-queue/{row.id}/retry", headers=owner_headers)
    assert rt.status_code == 200 and rt.json()["data"]["status"] == "scheduled"

    cn = client.post(
        f"/api/v1/email-queue/{row.id}/cancel", headers=owner_headers, json={"reason": "nope"}
    )
    assert cn.status_code == 200 and cn.json()["data"]["status"] == "cancelled"


def test_reschedule(client: TestClient, owner_headers: Headers, db_session: Session) -> None:
    row = _enqueued(db_session)
    when = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    resp = client.patch(
        f"/api/v1/email-queue/{row.id}",
        headers=owner_headers,
        json={"scheduled_for": when, "priority": 5},
    )
    assert resp.status_code == 200 and resp.json()["data"]["priority"] == 5


def test_send_now_conflict_on_sent(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    row = _enqueued(db_session)
    row.status = "sent"
    db_session.flush()
    assert (
        client.post(f"/api/v1/email-queue/{row.id}/send-now", headers=owner_headers).status_code
        == 409
    )


def test_requires_auth(client: TestClient) -> None:
    assert client.get("/api/v1/email-queue").status_code == 401
    assert client.post("/api/v1/email-queue/pause").status_code == 401
