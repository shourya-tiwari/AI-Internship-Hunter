"""Fake HTTP client for research-context tests - no network."""

from __future__ import annotations

from typing import Any

from app.core.http import PoliteClientError


class FakeHTTPClient:
    """Stands in for ``PoliteClient``. Serves ``pages`` by URL; misses raise."""

    def __init__(self, pages: dict[str, str] | None = None) -> None:
        self.pages = pages or {}
        self.requested: list[str] = []

    async def get_text(self, url: str, **_: Any) -> str:
        self.requested.append(url)
        if url in self.pages:
            return self.pages[url]
        raise PoliteClientError(f"no stub for {url}")

    async def aclose(self) -> None:
        return None
