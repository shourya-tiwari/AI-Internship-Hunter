"""Hunter.io email-enrichment provider (ADR-026, Q4).

Fully functional but **config-gated**: it does nothing unless
``settings["providers.config"]["hunter"]["api_key"]`` is set (and ``hunter`` is in
``settings["contacts.enrichment_providers"]``). Uses the public REST API over
``httpx`` - no SDK, consistent with ADR-025.

Endpoints used:
* ``GET /v2/email-finder`` - best-guess address for a named person at a domain;
* ``GET /v2/domain-search`` - known addresses at the domain (fallback / extra candidates).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.logging import get_logger
from app.integrations.enrichment.base import BaseEnrichmentProvider, EmailCandidate, EnrichmentQuery
from app.integrations.enrichment.registry import register

logger = get_logger(__name__)

_BASE_URL = "https://api.hunter.io/v2"
_TIMEOUT = 15.0

_STATUS_MAP = {
    "valid": ("deliverable", 0.9),
    "accept_all": ("risky", 0.5),
    "webmail": ("risky", 0.4),
    "invalid": ("invalid", 0.1),
    "disposable": ("invalid", 0.1),
    "unknown": ("unverified", 0.4),
}


@register
class HunterProvider(BaseEnrichmentProvider):
    key = "hunter"
    requires_config = ("api_key",)

    async def find_emails(self, query: EnrichmentQuery) -> AsyncIterator[EmailCandidate]:
        api_key = str(query.config.get("api_key") or "").strip()
        domain = (query.domain or "").strip().lower().lstrip("@")
        if not api_key or not domain:
            return

        async with httpx.AsyncClient(timeout=_TIMEOUT, base_url=_BASE_URL) as client:
            async for candidate in self._email_finder(client, api_key, domain, query):
                yield candidate
            async for candidate in self._domain_search(client, api_key, domain):
                yield candidate

    async def _get(
        self, client: httpx.AsyncClient, path: str, params: dict[str, Any]
    ) -> dict[str, Any] | None:
        try:
            resp = await client.get(path, params=params)
        except httpx.HTTPError as exc:
            logger.info("hunter_request_failed", path=path, error=str(exc))
            return None
        if resp.status_code == 429:
            logger.warning("hunter_rate_limited")
            return None
        if resp.status_code >= 400:
            logger.info("hunter_error", path=path, status=resp.status_code)
            return None
        body = resp.json()
        data = body.get("data")
        return data if isinstance(data, dict) else None

    async def _email_finder(
        self, client: httpx.AsyncClient, api_key: str, domain: str, query: EnrichmentQuery
    ) -> AsyncIterator[EmailCandidate]:
        params: dict[str, Any] = {"domain": domain, "api_key": api_key}
        if query.first_name and query.last_name:
            params["first_name"] = query.first_name
            params["last_name"] = query.last_name
        else:
            params["full_name"] = query.full_name
        data = await self._get(client, "/email-finder", params)
        if not data or not data.get("email"):
            return
        score = data.get("score")
        confidence = (float(score) / 100.0) if isinstance(score, (int, float)) else 0.6
        status, _ = _STATUS_MAP.get(
            str(data.get("verification", {}).get("status", "")), ("unverified", 0.0)
        )
        yield EmailCandidate(
            email=str(data["email"]),
            provider="hunter",
            confidence=round(max(confidence, 0.5), 3),
            verification_method="provider",
            verification_status=status,  # type: ignore[arg-type]
            provenance="hunter.io email-finder",
            raw={"score": score, "sources": data.get("sources", [])[:3]},
        )

    async def _domain_search(
        self, client: httpx.AsyncClient, api_key: str, domain: str
    ) -> AsyncIterator[EmailCandidate]:
        data = await self._get(
            client, "/domain-search", {"domain": domain, "api_key": api_key, "limit": 10}
        )
        if not data:
            return
        for entry in data.get("emails", []) or []:
            email = entry.get("value")
            if not email:
                continue
            conf = entry.get("confidence")
            confidence = (float(conf) / 100.0) if isinstance(conf, (int, float)) else 0.4
            status, _ = _STATUS_MAP.get(
                str(entry.get("verification", {}).get("status", "")), ("unverified", 0.0)
            )
            yield EmailCandidate(
                email=str(email),
                provider="hunter",
                confidence=round(confidence, 3),
                verification_method="provider",
                verification_status=status,  # type: ignore[arg-type]
                provenance="hunter.io domain-search",
                raw={"first_name": entry.get("first_name"), "last_name": entry.get("last_name")},
            )
