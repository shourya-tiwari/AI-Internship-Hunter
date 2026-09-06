"""Generic RSS / Atom careers-feed provider.

Config: ``{"feeds": [{"url": "...", "company": "Acme", "domain": "acme.ai"}]}``.
Each feed becomes one company; entries become jobs.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from time import struct_time
from typing import Any

import feedparser

from app.core.logging import get_logger
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany, RawJob
from app.integrations.sources.registry import register

logger = get_logger(__name__)


def _parse_struct_time(value: struct_time | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime(*value[:6], tzinfo=UTC)
    except (ValueError, TypeError):
        return None


@register
class RssProvider(BaseProvider):
    key = "rss"
    kind = "rss"
    requires_config = ("feeds",)

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        for feed in ctx.config.get("feeds", []):
            url = feed.get("url")
            if not url:
                continue
            try:
                text = await ctx.client.get_text(url)
            except Exception as exc:
                logger.warning("rss_feed_failed", url=url, error=str(exc))
                continue
            yield self._parse(feed, text)

    def _parse(self, feed: dict[str, Any], text: str) -> RawCompany:
        parsed = feedparser.parse(text)
        title = feed.get("company") or parsed.feed.get("title") or feed["url"]
        jobs = [
            RawJob(
                title=entry.get("title", "").strip(),
                url=entry.get("link", ""),
                description=entry.get("summary"),
                posted_at=_parse_struct_time(
                    entry.get("published_parsed") or entry.get("updated_parsed")
                ),
                raw={"guid": entry.get("id")},
            )
            for entry in parsed.entries
            if entry.get("link") and entry.get("title")
        ]
        return RawCompany(
            name=title,
            source_key=self.key,
            external_id=feed.get("domain") or feed["url"],
            source_url=parsed.feed.get("link") or feed["url"],
            website=(f"https://{feed['domain']}" if feed.get("domain") else None),
            domain=feed.get("domain"),
            careers_url=parsed.feed.get("link"),
            jobs=jobs,
            raw={"feed_url": feed["url"]},
        )
