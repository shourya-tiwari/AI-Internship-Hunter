"""Health / readiness probe tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_liveness_is_public(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_readiness_requires_auth(client: TestClient) -> None:
    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/problem+json")


def test_readiness_ok_with_owner(client: TestClient, owner_headers: dict[str, str]) -> None:
    resp = client.get("/api/v1/health/ready", headers=owner_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["ready"] is True
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["gmail"] == "skipped"


def test_readiness_ok_with_service_token(
    client: TestClient, service_headers: dict[str, str]
) -> None:
    resp = client.get("/api/v1/health/ready", headers=service_headers)
    assert resp.status_code == 200


def test_readiness_gmail_check_reports_error_when_not_connected(
    client: TestClient, owner_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """M11: with gmail + worker in READINESS_CHECKS, an unconnected Gmail fails the probe."""
    settings = client.app.state.settings  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "readiness_checks", ["database", "gmail", "worker"])

    resp = client.get("/api/v1/health/ready", headers=owner_headers)
    body = resp.json()
    assert body["checks"]["gmail"] == "error"  # no oauth_tokens row in a fresh test db
    assert body["checks"]["worker"] == "ok"  # "no runs yet" is not a hard failure
    assert body["ready"] is False
    assert resp.status_code == 503
