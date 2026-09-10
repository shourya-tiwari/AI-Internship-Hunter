"""Integration tests for /threads + /email-queue bulk + /analytics/outreach (M7/M8)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.email.models import EmailEvent, EmailQueue
from app.domains.outreach.models import OutreachMessage
from app.domains.threads.models import InboundMessage, Thread
from app.workers.tasks import drain_email_queue

Headers = dict[str, str]


@pytest.fixture(autouse=True)
def _no_broker(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    monkeypatch.setattr(drain_email_queue, "delay", lambda *a, **k: calls.append(1))
    return calls


def _seed(session: Session, *, gid: str = "t-1", status: str = "awaiting_reply") -> Thread:
    n = session.scalar(select(func.count()).select_from(Company)) or 0
    company = Company(name=f"T{n}", slug=f"t-{n}", domain=f"t{n}.ai", status="in_outreach")
    session.add(company)
    session.flush()
    contact = Contact(
        company_id=company.id,
        full_name="Rae",
        role_category="cto",
        is_decision_maker=True,
        email=f"rae{n}@t{n}.ai",
        email_status="verified",
    )
    session.add(contact)
    session.flush()
    cold = OutreachMessage(
        company_id=company.id,
        contact_id=contact.id,
        type="cold_email",
        channel="email",
        status="sent",
        subject="Hi",
        body="hello there",
    )
    session.add(cold)
    session.flush()
    row = EmailQueue(
        outreach_message_id=cold.id,
        company_id=company.id,
        contact_id=contact.id,
        to_email=contact.email,
        status="waiting_cooldown",
        cooldown_reason="reply_pause",
        gmail_thread_id=gid,
    )
    session.add(row)
    thread = Thread(
        company_id=company.id,
        contact_id=contact.id,
        gmail_thread_id=gid,
        subject="Hi",
        status=status,
        sentiment="positive",
    )
    session.add(thread)
    session.flush()
    session.add(
        InboundMessage(
            thread_id=thread.id,
            gmail_message_id=f"in-{n}",
            from_email=contact.email,
            subject="Re: Hi",
            body="Yes, keen to chat.",
            received_at=datetime.now(UTC),
            is_auto_reply=False,
            intent="positive",
        )
    )
    session.flush()
    return thread


def test_list_and_timeline(client: TestClient, owner_headers: Headers, db_session: Session) -> None:
    thread = _seed(db_session)
    listed = client.get(
        "/api/v1/threads", headers=owner_headers, params={"status": "awaiting_reply"}
    )
    assert listed.status_code == 200
    assert [t["id"] for t in listed.json()["data"]] == [str(thread.id)]

    detail = client.get(f"/api/v1/threads/{thread.id}", headers=owner_headers).json()["data"]
    kinds = [e["kind"] for e in detail["timeline"]]
    assert "outbound" in kinds and "inbound" in kinds


def test_resume_and_cancel_queue(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    thread = _seed(db_session, gid="t-resume")
    r = client.post(f"/api/v1/threads/{thread.id}/resume-queue", headers=owner_headers)
    assert r.status_code == 200 and r.json()["data"]["affected"] == 1
    row = db_session.scalar(select(EmailQueue).where(EmailQueue.gmail_thread_id == "t-resume"))
    assert row is not None and row.status == "scheduled"

    c = client.post(f"/api/v1/threads/{thread.id}/cancel-queue", headers=owner_headers)
    assert c.status_code == 200
    db_session.expire_all()
    row = db_session.scalar(select(EmailQueue).where(EmailQueue.gmail_thread_id == "t-resume"))
    assert row is not None and row.status == "cancelled"


def test_draft_reply_endpoint(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    thread = _seed(db_session, gid="t-draft", status="replied")
    resp = client.post(f"/api/v1/threads/{thread.id}/draft-reply", headers=owner_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["type"] == "reply_draft"


def test_patch_thread(client: TestClient, owner_headers: Headers, db_session: Session) -> None:
    thread = _seed(db_session, gid="t-patch")
    resp = client.patch(
        f"/api/v1/threads/{thread.id}",
        headers=owner_headers,
        json={"status": "closed", "max_followups": 1},
    )
    assert resp.status_code == 200 and resp.json()["data"]["status"] == "closed"


def test_bulk_enqueue_and_reorder_api(
    client: TestClient, owner_headers: Headers, db_session: Session, _no_broker: list
) -> None:
    from app.domains.settings.service import SettingsService

    SettingsService(db_session).apply(
        {"sending.window": {"start": "00:00", "end": "23:59", "timezone": "UTC"}}
    )
    company = Company(name="B", slug="b", domain="b.ai", status="ready")
    db_session.add(company)
    db_session.flush()
    ids = []
    for i in range(2):
        contact = Contact(
            company_id=company.id,
            full_name=f"c{i}",
            role_category="cto",
            is_decision_maker=True,
            email=f"b{i}@b.ai",
            email_status="verified",
        )
        db_session.add(contact)
        db_session.flush()
        m = OutreachMessage(
            company_id=company.id,
            contact_id=contact.id,
            type="cold_email",
            channel="email",
            status="approved",
            subject="s",
            body="b",
        )
        db_session.add(m)
        db_session.flush()

    dry = client.post(
        "/api/v1/email-queue/bulk-enqueue", headers=owner_headers, json={"dry_run": True}
    )
    assert dry.status_code == 200 and dry.json()["data"]["selected"] == 2

    real = client.post("/api/v1/email-queue/bulk-enqueue", headers=owner_headers, json={})
    assert real.status_code == 200 and _no_broker
    rows = db_session.scalars(select(EmailQueue)).all()
    assert len(rows) == 2

    ids = [str(r.id) for r in rows]
    ro = client.post(
        "/api/v1/email-queue/reorder", headers=owner_headers, json={"ordered_ids": ids[::-1]}
    )
    assert ro.status_code == 200
    assert [r["priority"] for r in ro.json()["data"]] == [10, 20]


def test_outreach_analytics(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    _seed(db_session, gid="t-an", status="replied")
    db_session.add_all(
        [
            EmailEvent(email_queue_id=_qid(db_session), type="sent", payload={}),
            EmailEvent(email_queue_id=_qid(db_session), type="sent", payload={}),
            EmailEvent(email_queue_id=_qid(db_session), type="bounced", payload={}),
        ]
    )
    db_session.flush()
    body = client.get("/api/v1/analytics/outreach", headers=owner_headers).json()["data"]
    assert body["sent"] == 2 and body["bounced"] == 1 and body["delivered"] == 1
    assert body["threads_replied"] >= 1
    assert "reply_rate" in body and "by_day" in body


def _qid(session: Session) -> object:
    return session.scalar(select(EmailQueue.id))
