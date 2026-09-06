"""Error envelope + correlation id tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_unknown_route_returns_problem_json(client: TestClient) -> None:
    resp = client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/problem+json")
    body = resp.json()
    assert body["type"].endswith("/not_found")
    assert body["status"] == 404
    assert body["instance"] == "/api/v1/does-not-exist"
    assert "correlation_id" in body


def test_correlation_id_is_echoed(client: TestClient) -> None:
    resp = client.get("/api/v1/health", headers={"X-Correlation-Id": "abc-123"})
    assert resp.headers["x-correlation-id"] == "abc-123"


def test_correlation_id_is_generated_when_absent(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.headers.get("x-correlation-id")
