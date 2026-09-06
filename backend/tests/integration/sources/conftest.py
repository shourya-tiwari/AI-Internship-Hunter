"""Helpers for provider contract tests.

Each provider is exercised against a :class:`httpx.MockTransport` serving recorded
fixtures, so the real ``PoliteClient`` (rate-limit, retry, ETag) is in the loop but
no network is touched.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.core.discovery import ProfileSnapshot
from app.core.http import PoliteClient
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def load_json_fixture(name: str) -> Any:
    return json.loads(load_fixture(name))


def _mock_client(routes: dict[str, httpx.Response]) -> PoliteClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        url = str(request.url)
        for needle, response in routes.items():
            if needle in url:
                return response
        return httpx.Response(404, text=f"no fixture for {url}")

    settings = get_settings().model_copy(update={"discovery_per_host_min_interval": 0.0})
    return PoliteClient(settings, transport=httpx.MockTransport(handler))


ContextFactory = Callable[[dict[str, httpx.Response], dict[str, Any]], DiscoveryContext]


@pytest.fixture
def make_context() -> ContextFactory:
    def _make(routes: dict[str, httpx.Response], config: dict[str, Any]) -> DiscoveryContext:
        return DiscoveryContext(
            client=_mock_client(routes), config=config, profile=ProfileSnapshot.empty()
        )

    return _make


async def collect(provider: BaseProvider, ctx: DiscoveryContext) -> list[RawCompany]:
    return [company async for company in provider.discover(ctx)]
