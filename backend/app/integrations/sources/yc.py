"""Y Combinator company provider.

Uses the community-maintained public dataset at ``yc-oss.github.io/api`` (no auth).
Config: ``{"tags": ["artificial-intelligence", "machine-learning"], "batches": ["W24"]}``.
``tags`` selects which tag files to pull; ``batches`` (optional) filters the result.
Yields companies only - YC data has no job postings.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from app.core.logging import get_logger
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany
from app.integrations.sources.registry import register

logger = get_logger(__name__)

_TAG_URL = "https://yc-oss.github.io/api/tags/{tag}.json"

_DEFAULT_TAGS = ("artificial-intelligence", "machine-learning", "generative-ai", "ai")

_AI_TAG_MAP = {
    "artificial-intelligence": "other",
    "ai": "other",
    "generative-ai": "generative-media",
    "machine-learning": "ml-platform",
    "nlp": "nlp",
    "computer-vision": "cv",
    "robotics": "robotics",
    "aiops": "ml-infra",
    "ml": "ml-platform",
}


def _size_hint(team_size: Any) -> int | None:
    try:
        n = int(team_size)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


@register
class YCProvider(BaseProvider):
    key = "yc"
    kind = "aggregator"
    requires_config = ()

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        tags = ctx.config.get("tags") or list(_DEFAULT_TAGS)
        batches = {b.upper() for b in ctx.config.get("batches", [])}
        seen: set[str] = set()

        for tag in tags:
            try:
                companies = await ctx.client.get_json(_TAG_URL.format(tag=tag), check_robots=False)
            except Exception as exc:
                logger.warning("yc_tag_failed", tag=tag, error=str(exc))
                continue

            for company in companies:
                if company.get("status") == "Inactive":
                    continue
                if batches and str(company.get("batch", "")).upper() not in batches:
                    continue
                slug = str(company.get("slug") or company.get("name", "")).lower()
                if not slug or slug in seen:
                    continue
                seen.add(slug)
                yield self._to_company(company)

    def _to_company(self, c: dict[str, Any]) -> RawCompany:
        raw_tags = [str(t).lower().replace(" ", "-") for t in c.get("tags", [])]
        ai_domains = sorted({_AI_TAG_MAP[t] for t in raw_tags if t in _AI_TAG_MAP})
        locations = c.get("all_locations") or ""
        return RawCompany(
            name=c["name"],
            source_key=self.key,
            external_id=str(c.get("id") or c.get("slug")),
            source_url=c.get("url"),
            website=c.get("website") or None,
            location=locations.split(";")[0].strip() or None,
            size_hint=_size_hint(c.get("team_size")),
            description=c.get("one_liner") or c.get("long_description"),
            ai_domain_hints=ai_domains or ["other"],
            tech_hints=raw_tags,
            raw={"batch": c.get("batch"), "industry": c.get("industry")},
        )
