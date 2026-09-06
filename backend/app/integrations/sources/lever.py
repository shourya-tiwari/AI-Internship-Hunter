"""Lever job-board provider.

Public JSON API, no auth: ``https://api.lever.co/v0/postings/{site}?mode=json``.
Config: ``{"sites": ["site-slug", ...]}``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime

from app.core.logging import get_logger
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany, RawJob
from app.integrations.sources.registry import register

logger = get_logger(__name__)

_API = "https://api.lever.co/v0/postings"


def _from_ms(value: int | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (ValueError, OSError, TypeError):
        return None


@register
class LeverProvider(BaseProvider):
    key = "lever"
    kind = "ats"
    requires_config = ("sites",)

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        for site in ctx.config.get("sites", []):
            try:
                yield await self._site(ctx, str(site))
            except Exception as exc:
                logger.warning("lever_site_failed", site=site, error=str(exc))

    async def _site(self, ctx: DiscoveryContext, site: str) -> RawCompany:
        postings = await ctx.client.get_json(f"{_API}/{site}?mode=json", check_robots=False)

        jobs: list[RawJob] = []
        for posting in postings:
            categories = posting.get("categories") or {}
            workplace = (posting.get("workplaceType") or "").lower()
            jobs.append(
                RawJob(
                    title=posting.get("text", ""),
                    url=posting.get("hostedUrl", ""),
                    location=categories.get("location"),
                    is_remote="remote" in workplace or None,
                    employment_type=(categories.get("commitment") or "").lower() or None,
                    description=posting.get("descriptionPlain") or posting.get("description"),
                    posted_at=_from_ms(posting.get("createdAt")),
                    ats_provider="lever",
                    ats_job_id=str(posting.get("id")),
                    raw={"team": categories.get("team")},
                )
            )

        return RawCompany(
            name=site.replace("-", " ").title(),
            source_key=self.key,
            external_id=site,
            source_url=f"https://jobs.lever.co/{site}",
            careers_url=f"https://jobs.lever.co/{site}",
            jobs=[j for j in jobs if j.url and j.title],
            raw={"site": site},
        )
