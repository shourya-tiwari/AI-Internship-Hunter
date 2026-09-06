"""Unit tests for the polite async HTTP client."""

from __future__ import annotations

import time

import httpx
import pytest

from app.core.config import get_settings
from app.core.http import PoliteClient, PoliteClientError, RobotsDisallowed


def _client(handler, **overrides) -> PoliteClient:
    settings = get_settings().model_copy(update={"discovery_max_retries": 2, **overrides})
    return PoliteClient(settings, transport=httpx.MockTransport(handler))


async def test_retries_then_succeeds_on_5xx() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    async with _client(handler, discovery_per_host_min_interval=0.0) as client:
        data = await client.get_json("https://api.example.com/x", check_robots=False)

    assert data == {"ok": True}
    assert calls["n"] == 3


async def test_gives_up_after_max_retries() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    async with _client(handler, discovery_per_host_min_interval=0.0) as client:
        with pytest.raises(PoliteClientError):
            await client.get("https://api.example.com/x", check_robots=False)


async def test_per_host_rate_limiting_spaces_requests() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    async with _client(handler, discovery_per_host_min_interval=0.15) as client:
        start = time.monotonic()
        await client.get_json("https://h.example.com/a", check_robots=False)
        await client.get_json("https://h.example.com/b", check_robots=False)
        elapsed = time.monotonic() - start

    assert elapsed >= 0.15


async def test_robots_disallow_is_enforced() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/")
        return httpx.Response(200, text="ok")

    async with _client(handler, discovery_per_host_min_interval=0.0) as client:
        with pytest.raises(RobotsDisallowed):
            await client.get("https://site.example.com/private/x")
        assert await client.get_text("https://site.example.com/public/x") == "ok"


async def test_conditional_get_uses_etag_cache() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, headers={"ETag": '"v1"'}, text="body")

    async with _client(handler, discovery_per_host_min_interval=0.0) as client:
        first = await client.get_text("https://c.example.com/x", check_robots=False)
        second = await client.get_text("https://c.example.com/x", check_robots=False)

    assert first == second == "body"
    assert calls["n"] == 2
