"""A polite async HTTP client for discovery providers.

Features (all configurable via :class:`app.core.config.Settings`):

* a global concurrency limit (semaphore);
* per-host rate limiting - a minimum interval between requests to the same host;
* retry with exponential backoff on ``429`` / ``5xx`` / transport errors,
  honouring ``Retry-After``;
* ``robots.txt`` checks for HTML fetches (ATS JSON APIs opt out);
* in-run ``ETag`` / ``Last-Modified`` conditional GETs.

Providers never construct this directly - the discovery pipeline builds one
:class:`PoliteClient` per run and passes it in the ``DiscoveryContext``.
"""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from types import TracebackType
from typing import Any, Protocol, Self, runtime_checkable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


@runtime_checkable
class HttpFetcher(Protocol):
    """The slice of :class:`PoliteClient` that page-fetching consumers need.

    Lives in ``core`` so ``integrations`` (which must not import ``pipelines``) and
    ``pipelines`` can share one fakeable type.
    """

    async def get_text(self, url: str, **kwargs: Any) -> str: ...

    async def aclose(self) -> None: ...


class PoliteClientError(RuntimeError):
    """Raised when a request ultimately fails or is disallowed by robots.txt."""


class RobotsDisallowed(PoliteClientError):
    """The target URL is disallowed by the host's robots.txt."""


class _HostRateLimiter:
    """Serialises access per host and enforces a minimum inter-request gap."""

    def __init__(self, min_interval: float) -> None:
        self._min_interval = min_interval
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_call: dict[str, float] = {}

    async def wait(self, host: str) -> None:
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            elapsed = time.monotonic() - self._last_call.get(host, 0.0)
            if elapsed < self._min_interval:
                await asyncio.sleep(self._min_interval - elapsed)
            self._last_call[host] = time.monotonic()


class PoliteClient:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._rate = _HostRateLimiter(self._settings.discovery_per_host_min_interval)
        self._sem = asyncio.Semaphore(self._settings.discovery_max_concurrency)
        self._robots: dict[str, RobotFileParser | None] = {}
        self._robots_locks: dict[str, asyncio.Lock] = {}
        self._etags: dict[str, tuple[str, bytes]] = {}
        self._client = httpx.AsyncClient(
            headers={"User-Agent": self._settings.discovery_user_agent},
            timeout=self._settings.discovery_http_timeout,
            follow_redirects=True,
            transport=transport,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    # -- public API -----------------------------------------------------------
    async def get(self, url: str, *, check_robots: bool = True, **kwargs: Any) -> httpx.Response:
        if check_robots and self._settings.discovery_respect_robots:
            await self._ensure_allowed(url)
        return await self._request("GET", url, **kwargs)

    async def get_json(self, url: str, **kwargs: Any) -> Any:
        response = await self.get(url, **kwargs)
        return response.json()

    async def get_text(self, url: str, **kwargs: Any) -> str:
        response = await self.get(url, **kwargs)
        return response.text

    async def post_json(self, url: str, *, json: Any = None, **kwargs: Any) -> Any:
        response = await self._request("POST", url, json=json, **kwargs)
        return response.json()

    # -- internals ----------------------------------------------------------------
    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        host = urlsplit(url).netloc
        headers = dict(kwargs.pop("headers", {}) or {})
        cached = self._etags.get(url) if method == "GET" else None
        if cached:
            headers["If-None-Match"] = cached[0]

        attempts = self._settings.discovery_max_retries + 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            await self._rate.wait(host)
            async with self._sem:
                try:
                    response = await self._client.request(method, url, headers=headers, **kwargs)
                except (httpx.TransportError, httpx.TimeoutException) as exc:
                    last_exc = exc
                else:
                    if response.status_code == 304 and cached:
                        return httpx.Response(200, content=cached[1], request=response.request)
                    if response.status_code not in _RETRY_STATUS:
                        response.raise_for_status()
                        self._store_etag(method, url, response)
                        return response
                    last_exc = httpx.HTTPStatusError(
                        f"{response.status_code} for {url}",
                        request=response.request,
                        response=response,
                    )
                    if attempt < attempts - 1:
                        await asyncio.sleep(self._backoff(attempt, response))
                    continue

            if attempt < attempts - 1:
                await asyncio.sleep(self._backoff(attempt, None))

        raise PoliteClientError(f"request to {url} failed after {attempts} attempts") from last_exc

    def _store_etag(self, method: str, url: str, response: httpx.Response) -> None:
        if method == "GET" and (etag := response.headers.get("ETag")):
            self._etags[url] = (etag, response.content)

    @staticmethod
    def _backoff(attempt: int, response: httpx.Response | None) -> float:
        if response is not None and (retry_after := response.headers.get("Retry-After")):
            with suppress(ValueError):
                return min(float(retry_after), 30.0)
        return min(2.0**attempt, 30.0)

    async def _ensure_allowed(self, url: str) -> None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        lock = self._robots_locks.setdefault(origin, asyncio.Lock())
        async with lock:
            if origin not in self._robots:
                self._robots[origin] = await self._load_robots(origin)
        parser = self._robots[origin]
        if parser is not None and not parser.can_fetch(self._settings.discovery_user_agent, url):
            raise RobotsDisallowed(f"robots.txt disallows {url}")

    async def _load_robots(self, origin: str) -> RobotFileParser | None:
        parser = RobotFileParser()
        try:
            response = await self._client.get(f"{origin}/robots.txt")
        except (httpx.TransportError, httpx.TimeoutException):
            return None
        if response.status_code >= 400:
            return None  # no robots.txt -> allow all
        parser.parse(response.text.splitlines())
        return parser
