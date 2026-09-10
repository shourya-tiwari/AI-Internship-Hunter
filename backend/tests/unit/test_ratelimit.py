"""Unit tests for the token-bucket rate limiter (M11)."""

from __future__ import annotations

from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.core.config import Settings
from app.core.ratelimit import RateLimitMiddleware


def _app(**overrides: object) -> TestClient:
    async def ok(_request: object) -> PlainTextResponse:
        return PlainTextResponse("ok")

    params: dict[str, object] = {
        "rate_limit_enabled": True,
        "rate_limit_per_minute": 60,
        "rate_limit_burst": 3,
    }
    params.update(overrides)
    settings = Settings(**params)  # type: ignore[arg-type]
    app = Starlette(
        routes=[Route("/x", ok), Route("/api/v1/health", ok)],
        middleware=[],
    )
    app.add_middleware(RateLimitMiddleware, settings=settings)
    return TestClient(app)


def test_burst_is_allowed_then_429() -> None:
    client = _app()
    for _ in range(3):
        assert client.get("/x").status_code == 200
    resp = client.get("/x")
    assert resp.status_code == 429
    assert resp.headers["content-type"] == "application/problem+json"
    assert int(resp.headers["retry-after"]) >= 1


def test_health_is_exempt() -> None:
    client = _app(rate_limit_burst=1)
    for _ in range(10):
        assert client.get("/api/v1/health").status_code == 200


def test_disabled_never_limits() -> None:
    client = _app(rate_limit_enabled=False, rate_limit_burst=1)
    for _ in range(10):
        assert client.get("/x").status_code == 200


def test_separate_tokens_have_separate_buckets() -> None:
    client = _app()
    a = {"Authorization": "Bearer aaa"}
    b = {"Authorization": "Bearer bbb"}
    for _ in range(3):
        assert client.get("/x", headers=a).status_code == 200
    assert client.get("/x", headers=a).status_code == 429
    assert client.get("/x", headers=b).status_code == 200  # b's bucket is full
