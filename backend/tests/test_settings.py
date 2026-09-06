"""Runtime settings endpoint tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.domains.settings.defaults import DEFAULT_SETTINGS


def test_get_settings_returns_grouped_defaults(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    resp = client.get("/api/v1/settings", headers=owner_headers)
    assert resp.status_code == 200
    groups = resp.json()["data"]["groups"]
    assert groups["sending"]["default_mode"] == "manual"
    assert groups["sending"]["daily_cap"] == 20
    assert groups["providers"]["enabled"] == ["greenhouse", "lever", "ashby", "yc"]


def test_patch_settings_persists(client: TestClient, owner_headers: dict[str, str]) -> None:
    resp = client.patch(
        "/api/v1/settings",
        json={"sending.daily_cap": 45, "sending.global_paused": True},
        headers=owner_headers,
    )
    assert resp.status_code == 200
    sending = resp.json()["data"]["groups"]["sending"]
    assert sending["daily_cap"] == 45
    assert sending["global_paused"] is True

    again = client.get("/api/v1/settings", headers=owner_headers).json()["data"]["groups"]
    assert again["sending"]["daily_cap"] == 45


def test_patch_unknown_key_is_rejected(client: TestClient, owner_headers: dict[str, str]) -> None:
    resp = client.patch("/api/v1/settings", json={"totally.unknown": 1}, headers=owner_headers)
    assert resp.status_code == 422


def test_patch_empty_body_is_rejected(client: TestClient, owner_headers: dict[str, str]) -> None:
    resp = client.patch("/api/v1/settings", json={}, headers=owner_headers)
    assert resp.status_code == 422


def test_settings_requires_auth(client: TestClient) -> None:
    assert client.get("/api/v1/settings").status_code == 401


def test_seed_migration_mirrors_default_settings(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    """The DB seed and the in-code defaults must agree (they are maintained separately)."""
    groups = client.get("/api/v1/settings", headers=owner_headers).json()["data"]["groups"]
    flat = {
        f"{group}.{leaf}": value for group, items in groups.items() for leaf, value in items.items()
    }
    assert flat == DEFAULT_SETTINGS
