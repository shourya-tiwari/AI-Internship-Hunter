"""Profile endpoint tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_get_profile_returns_seeded_empty_singleton(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    resp = client.get("/api/v1/profile", headers=owner_headers)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["full_name"] is None
    assert data["skills"] == []
    assert data["sending_timezone"] == "Asia/Kolkata"
    assert data["profile_complete"] is False


def test_put_profile_replaces_and_marks_complete(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    payload = {
        "full_name": "Shourya Tiwari",
        "headline": "AI/ML intern candidate",
        "from_email": "shourya@example.com",
        "github_url": "https://github.com/shourya",
        "skills": [{"name": "Python", "level": "advanced"}],
        "projects": [
            {
                "name": "RAG eval",
                "blurb": "eval harness",
                "url": "https://x.dev",
                "domains": ["rag"],
            }
        ],
        "target_roles": ["ML Engineer Intern"],
    }
    resp = client.put("/api/v1/profile", json=payload, headers=owner_headers)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["full_name"] == "Shourya Tiwari"
    assert data["profile_complete"] is True
    assert data["skills"][0]["name"] == "Python"

    # persisted + reflected by /me
    assert client.get("/api/v1/profile", headers=owner_headers).json()["data"]["profile_complete"]
    assert client.get("/api/v1/me", headers=owner_headers).json()["data"]["profile_complete"]


def test_put_profile_rejects_bad_url(client: TestClient, owner_headers: dict[str, str]) -> None:
    resp = client.put("/api/v1/profile", json={"github_url": "not-a-url"}, headers=owner_headers)
    assert resp.status_code == 422
    body = resp.json()
    assert body["type"].endswith("/validation")
    assert body["errors"][0]["field"] == "github_url"


def test_profile_requires_auth(client: TestClient) -> None:
    assert client.get("/api/v1/profile").status_code == 401
    assert client.put("/api/v1/profile", json={}).status_code == 401
