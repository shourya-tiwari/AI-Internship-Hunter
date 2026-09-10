"""Integration tests for the outreach + resume API (M5)."""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.outreach.models import OutreachMessage
from app.workers.tasks import run_outreach_gen_task

Headers = dict[str, str]


@pytest.fixture(autouse=True)
def _no_broker(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    monkeypatch.setattr(run_outreach_gen_task, "delay", lambda *a, **k: calls.append((a, k)))
    return calls


def _seed_message(session: Session, **kw: object) -> OutreachMessage:
    company = Company(name="Aria AI", slug="aria", domain="aria.ai", status="ready")
    session.add(company)
    session.flush()
    contact = Contact(
        company_id=company.id,
        full_name="Lee Park",
        role_title="CTO",
        role_category="cto",
        is_decision_maker=True,
        email="lee@aria.ai",
        email_status="verified",
    )
    session.add(contact)
    session.flush()
    msg = OutreachMessage(
        company_id=company.id,
        contact_id=contact.id,
        type="cold_email",
        channel="email",
        status="draft",
        subject="Contributing at Aria",
        body="Original body about retrieval agents.",
        personalization_score=64,
        needs_review=True,
        model="echo:test",
        prompt_version="outreach_cold_v1",
    )
    for k, v in kw.items():
        setattr(msg, k, v)
    session.add(msg)
    session.flush()
    return msg


def test_list_and_get_outreach(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    msg = _seed_message(db_session)
    resp = client.get("/api/v1/outreach", headers=owner_headers, params={"needs_review": "true"})
    assert resp.status_code == 200
    assert [m["id"] for m in resp.json()["data"]] == [str(msg.id)]

    one = client.get(f"/api/v1/outreach/{msg.id}", headers=owner_headers)
    assert one.status_code == 200
    assert one.json()["data"]["subject"] == "Contributing at Aria"


def test_patch_body_marks_edited(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    msg = _seed_message(db_session)
    resp = client.patch(
        f"/api/v1/outreach/{msg.id}", headers=owner_headers, json={"body": "Tighter, sharper body."}
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["body"] == "Tighter, sharper body." and data["edited_by_user"] is True


def test_patch_empty_is_422(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    msg = _seed_message(db_session)
    assert (
        client.patch(f"/api/v1/outreach/{msg.id}", headers=owner_headers, json={}).status_code
        == 422
    )


def test_approve_enqueues_then_reject_cancels(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    msg = _seed_message(db_session)
    ok = client.post(f"/api/v1/outreach/{msg.id}/approve", headers=owner_headers)
    assert ok.status_code == 200
    data = ok.json()["data"]
    assert data["message"]["status"] == "approved"
    assert data["queue"] is not None and data["queue"]["status"] == "scheduled"

    rej = client.post(
        f"/api/v1/outreach/{msg.id}/reject", headers=owner_headers, json={"reason": "wrong angle"}
    )
    assert rej.status_code == 200 and rej.json()["data"]["status"] == "rejected"
    from app.domains.email.models import EmailQueue

    q = db_session.get(EmailQueue, data["queue"]["id"])
    assert q is not None and q.status == "cancelled"


def test_regenerate_supersedes_and_rescore(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    msg = _seed_message(db_session)
    resp = client.post(
        f"/api/v1/outreach/{msg.id}/regenerate",
        headers=owner_headers,
        json={"instructions": "lead with their seed round"},
    )
    assert resp.status_code == 200, resp.text
    fresh = resp.json()["data"]
    assert fresh["id"] != str(msg.id) and fresh["status"] == "draft"
    db_session.expire_all()
    prior = db_session.get(OutreachMessage, msg.id)
    assert prior is not None and prior.status == "superseded"


def test_outreach_gen_stage_trigger(
    client: TestClient, owner_headers: Headers, _no_broker: list
) -> None:
    resp = client.post("/api/v1/pipeline/stages/outreach-gen:run", headers=owner_headers, json={})
    assert resp.status_code == 202, resp.text
    assert resp.json()["data"]["kind"] == "outreach_gen"
    assert _no_broker


# --------------------------------------------------------------------------- #
# resumes                                                                     #
# --------------------------------------------------------------------------- #


def _upload(client: TestClient, headers: Headers, *, key: str, is_default: bool = False):
    return client.post(
        "/api/v1/resumes",
        headers=headers,
        files={"file": ("resume.pdf", io.BytesIO(b"%PDF-1.4 fake"), "application/pdf")},
        data={"key": key, "label": f"{key} resume", "is_default": str(is_default).lower()},
    )


def test_resume_upload_list_delete(client: TestClient, owner_headers: Headers) -> None:
    up = _upload(client, owner_headers, key="llm", is_default=True)
    assert up.status_code == 201, up.text
    rid = up.json()["data"]["id"]

    listed = client.get("/api/v1/resumes", headers=owner_headers).json()["data"]
    assert [r["key"] for r in listed] == ["llm"] and listed[0]["is_default"] is True

    dup = _upload(client, owner_headers, key="llm")
    assert dup.status_code == 409

    bad = _upload(client, owner_headers, key="not-a-key")
    assert bad.status_code == 422

    assert client.delete(f"/api/v1/resumes/{rid}", headers=owner_headers).status_code == 204
    assert client.get("/api/v1/resumes", headers=owner_headers).json()["data"] == []
