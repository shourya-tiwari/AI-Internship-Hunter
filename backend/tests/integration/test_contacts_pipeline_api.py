"""Integration tests for the contact-discovery API endpoints (M4)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domains.contacts.models import Contact
from app.domains.settings.service import SettingsService
from app.workers.tasks import run_contact_discovery_task

Headers = dict[str, str]


@pytest.fixture(autouse=True)
def _no_broker(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    monkeypatch.setattr(run_contact_discovery_task, "delay", lambda *a, **k: calls.append((a, k)))
    return calls


def test_discover_contacts_triggers_scoped_run(
    client: TestClient, owner_headers: Headers, make_company, _no_broker: list
) -> None:
    company = make_company()
    resp = client.post(
        f"/api/v1/companies/{company['id']}/contacts:discover", headers=owner_headers
    )
    assert resp.status_code == 202, resp.text
    body = resp.json()["data"]
    assert body["kind"] == "contact_discovery" and body["status"] == "running"
    assert _no_broker and _no_broker[0][0][1] == [company["id"]]


def test_discover_contacts_unknown_company_404(client: TestClient, owner_headers: Headers) -> None:
    resp = client.post(
        "/api/v1/companies/00000000-0000-0000-0000-000000000000/contacts:discover",
        headers=owner_headers,
    )
    assert resp.status_code == 404


def test_verify_email_runs_and_returns_contact(
    client: TestClient, owner_headers: Headers, make_company, db_session: Session
) -> None:
    SettingsService(db_session).apply({"contacts.email_verification_mode": "off"})
    company = make_company()
    created = client.post(
        "/api/v1/contacts",
        json={"company_id": company["id"], "full_name": "Priya Nair", "role_title": "CTO"},
        headers=owner_headers,
    ).json()["data"]

    resp = client.post(f"/api/v1/contacts/{created['id']}/verify-email", headers=owner_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["id"] == created["id"]
    # verification mode "off" cannot confirm deliverability -> no guessed email promoted
    assert data["email"] is None
    contact = db_session.get(Contact, created["id"])
    assert contact is not None and contact.email_candidates  # candidates recorded with provenance


def test_verify_email_unknown_contact_404(client: TestClient, owner_headers: Headers) -> None:
    resp = client.post(
        "/api/v1/contacts/00000000-0000-0000-0000-000000000000/verify-email",
        headers=owner_headers,
    )
    assert resp.status_code == 404
