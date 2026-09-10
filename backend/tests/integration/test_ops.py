"""Integration tests for M11 ops: idempotency, dead-letter queue, GDPR, metrics."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.workers.tasks as tasks_module
from app.domains.contacts.models import Contact
from app.domains.ops.deadletter import DeadLetterService, register_requeue
from app.domains.ops.models import DeadLetterTask, IdempotencyKey
from app.domains.suppression.service import SuppressionService

Headers = dict[str, str]


@pytest.fixture(autouse=True)
def _no_broker(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    for name in (
        "run_discovery_task",
        "run_research_task",
        "run_reporting_task",
        "run_retention_task",
    ):
        task = getattr(tasks_module, name)
        monkeypatch.setattr(task, "delay", lambda *a, _n=name, **k: calls.append((_n, a, k)))
    return calls


# -- Idempotency-Key ---------------------------------------------------------
def test_idempotency_key_replays_without_retriggering(
    client: TestClient, owner_headers: Headers, _no_broker: list, db_session: Session
) -> None:
    key = {"Idempotency-Key": "abc-123", **owner_headers}
    r1 = client.post("/api/v1/pipeline/stages/discovery:run", json={}, headers=key)
    assert r1.status_code == 202
    run_id = r1.json()["data"]["run_id"]

    r2 = client.post("/api/v1/pipeline/stages/discovery:run", json={}, headers=key)
    assert r2.status_code == 202
    assert r2.json()["data"]["run_id"] == run_id  # same run, replayed

    assert len(_no_broker) == 1  # dispatched exactly once
    assert db_session.scalar(select(func.count()).select_from(IdempotencyKey)) == 1


def test_idempotency_key_is_scoped_per_route(
    client: TestClient, owner_headers: Headers, _no_broker: list
) -> None:
    key = {"Idempotency-Key": "shared", **owner_headers}
    a = client.post("/api/v1/pipeline/stages/discovery:run", json={}, headers=key)
    b = client.post("/api/v1/pipeline/stages/research:run", json={}, headers=key)
    assert a.json()["data"]["run_id"] != b.json()["data"]["run_id"]
    assert len(_no_broker) == 2


def test_no_key_means_no_dedup(
    client: TestClient, owner_headers: Headers, _no_broker: list
) -> None:
    client.post("/api/v1/pipeline/stages/discovery:run", json={}, headers=owner_headers)
    client.post("/api/v1/pipeline/stages/discovery:run", json={}, headers=owner_headers)
    assert len(_no_broker) == 2


# -- Dead-letter queue ------------------------------------------------------
def test_dead_letter_record_list_and_discard(db_session: Session) -> None:
    svc = DeadLetterService(db_session)
    svc.record(
        task_name="workers.run_discovery",
        task_id="celery-1",
        args=["run-1"],
        kwargs={},
        error="OperationalError: connection reset",
        traceback="Traceback...",
        retries=3,
        correlation_id="wf-1",
    )
    db_session.flush()

    rows = svc.list_tasks()
    assert len(rows) == 1 and rows[0].task_name == "workers.run_discovery"
    assert svc.count_pending() == 1

    svc.discard(uuid.UUID(rows[0].id))
    assert db_session.scalar(select(func.count()).select_from(DeadLetterTask)) == 0


def test_dead_letter_requeue_dispatches_and_deletes(db_session: Session) -> None:
    dispatched: list = []
    register_requeue("workers.fake", lambda *a, **k: dispatched.append((a, k)))

    svc = DeadLetterService(db_session)
    row = svc.record(
        task_name="workers.fake",
        task_id=None,
        args=["x", 1],
        kwargs={"force": True},
        error="boom",
        traceback=None,
        retries=3,
        correlation_id=None,
    )
    db_session.flush()

    svc.requeue(row.id)
    assert dispatched == [(("x", 1), {"force": True})]
    assert db_session.get(DeadLetterTask, row.id) is None


def test_dead_letters_endpoint(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    DeadLetterService(db_session).record(
        task_name="workers.run_research",
        task_id="t",
        args=[],
        kwargs={},
        error="err",
        traceback=None,
        retries=1,
        correlation_id=None,
    )
    db_session.flush()
    resp = client.get("/api/v1/admin/dead-letters", headers=owner_headers)
    assert resp.status_code == 200
    assert resp.json()["data"][0]["task_name"] == "workers.run_research"


# -- GDPR -----------------------------------------------------------------
def _contact(session: Session, email: str) -> Contact:
    from app.domains.companies.models import Company

    company = Company(name=f"C-{email}", slug=f"c-{uuid.uuid4().hex[:8]}", status="ready")
    session.add(company)
    session.flush()
    c = Contact(
        company_id=company.id,
        full_name="Data Subject",
        role_category="engineering_manager",
        email=email,
        email_status="verified",
    )
    session.add(c)
    session.flush()
    return c


def test_gdpr_export_returns_everything_for_an_email(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    _contact(db_session, "subject@acme.test")
    resp = client.get(
        "/api/v1/gdpr/export", params={"email": "SUBJECT@acme.test"}, headers=owner_headers
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["email"] == "subject@acme.test"
    assert len(data["contacts"]) == 1


def test_gdpr_erase_hard_deletes_and_suppresses(
    client: TestClient, owner_headers: Headers, db_session: Session
) -> None:
    _contact(db_session, "erase-me@acme.test")
    resp = client.post(
        "/api/v1/gdpr/erase", json={"email": "erase-me@acme.test"}, headers=owner_headers
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["contacts_deleted"] == 1

    remaining = db_session.scalar(
        select(func.count()).select_from(Contact).where(Contact.email == "erase-me@acme.test")
    )
    assert remaining == 0
    assert SuppressionService(db_session).is_suppressed("erase-me@acme.test")


# -- metrics --------------------------------------------------------------
def test_metrics_endpoint_prometheus_text(client: TestClient, owner_headers: Headers) -> None:
    resp = client.get("/api/v1/metrics", headers=owner_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    assert "aih_email_queue_depth" in resp.text
    assert "aih_dead_letter_pending" in resp.text


def test_diagnostics_endpoint(client: TestClient, owner_headers: Headers) -> None:
    resp = client.get("/api/v1/admin/diagnostics", headers=owner_headers)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert "queue_depth" in body and "version" in body
