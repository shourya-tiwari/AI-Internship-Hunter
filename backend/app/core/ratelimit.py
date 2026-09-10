"""In-process API rate limiting (M11, ADR-033).

A token-bucket per caller (bearer token if present, else client IP). Sized for a
single operator plus n8n: it only trips on a runaway client (a loop hammering a
``:run`` endpoint, a leaked token). ``/health`` is always exempt so probes never
get throttled. Returns ``429`` + ``application/problem+json`` with ``Retry-After``.

Process-local - fine for the single-container deployment. If the API is ever
scaled out, move the bucket to Redis.
"""

from __future__ import annotations

import hashlib
import time

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings

_EXEMPT_PREFIXES = ("/api/v1/health", "/health")


class _Bucket:
    __slots__ = ("tokens", "updated")

    def __init__(self, tokens: float) -> None:
        self.tokens = tokens
        self.updated = time.monotonic()


class RateLimitMiddleware:
    """Token-bucket limiter. ``rate_per_minute`` refill, ``burst`` capacity."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.enabled = settings.rate_limit_enabled
        self.rate_per_sec = max(settings.rate_limit_per_minute, 1) / 60.0
        self.capacity = float(max(settings.rate_limit_burst, 1))
        self._buckets: dict[str, _Bucket] = {}

    def _key(self, scope: Scope) -> str:
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        auth = headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return "t:" + hashlib.sha256(auth[7:].encode()).hexdigest()[:16]
        client = scope.get("client")
        return "ip:" + (client[0] if client else "unknown")

    def _allow(self, key: str) -> tuple[bool, float]:
        now = time.monotonic()
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = self._buckets[key] = _Bucket(self.capacity)
        elapsed = now - bucket.updated
        bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.rate_per_sec)
        bucket.updated = now
        if bucket.tokens >= 1.0:
            bucket.tokens -= 1.0
            return True, 0.0
        retry_after = (1.0 - bucket.tokens) / self.rate_per_sec
        return False, retry_after

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.enabled:
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path.startswith(_EXEMPT_PREFIXES):
            await self.app(scope, receive, send)
            return

        allowed, retry_after = self._allow(self._key(scope))
        if allowed:
            await self.app(scope, receive, send)
            return

        body = (
            b'{"type":"https://errors.aih.local/rate_limited",'
            b'"title":"Too many requests","status":429,'
            b'"detail":"Rate limit exceeded; slow down."}'
        )
        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/problem+json"),
                    (b"retry-after", str(max(1, round(retry_after))).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
