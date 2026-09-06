"""`/me` tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_me_requires_auth(client: TestClient) -> None:
    assert client.get("/api/v1/me").status_code == 401


def test_me_rejects_wrong_token(client: TestClient) -> None:
    resp = client.get("/api/v1/me", headers={"Authorization": "Bearer nope"})
    assert resp.status_code == 401


def test_me_returns_owner_identity(client: TestClient, owner_headers: dict[str, str]) -> None:
    resp = client.get("/api/v1/me", headers=owner_headers)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["role"] == "owner"
    assert data["email"] == "owner@test.local"
    assert data["profile_complete"] is False


def test_me_service_token_is_forbidden(client: TestClient, service_headers: dict[str, str]) -> None:
    # /me is owner-only; a service token must not pass.
    assert client.get("/api/v1/me", headers=service_headers).status_code == 401
