"""Company careers-page provider (best effort).

Config::

    {
      "pages": [{"url": "https://acme.ai/careers", "company": "Acme", "domain": "acme.ai"}],
      "overrides": {"acme.ai": {"job_link_selector": "a.posting-title"}}
    }

Per-domain ``job_link_selector`` (a CSS selector for the job anchors) is used when
present; otherwise anchors are matched heuristically by href/text.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.core.logging import get_logger
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany, RawJob
from app.integrations.sources.registry import register

logger = get_logger(__name__)

_JOB_HREF = re.compile(
    r"(/jobs?/|/careers?/|/positions?/|/opening|/vacan|greenhouse\.io|lever\.co|"
    r"ashbyhq\.com|workable\.com|/apply/)",
    re.IGNORECASE,
)
_TITLE_HINT = re.compile(
    r"\b(engineer|scientist|intern|developer|researcher|manager|designer|analyst|lead)\b",
    re.IGNORECASE,
)


@register
class CareersPageProvider(BaseProvider):
    key = "careers_page"
    kind = "careers"
    requires_config = ("pages",)

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        overrides = ctx.config.get("overrides", {}) or {}
        for page in ctx.config.get("pages", []):
            url = page.get("url")
            if not url:
                continue
            try:
                html = await ctx.client.get_text(url)
            except Exception as exc:
                logger.warning("careers_page_failed", url=url, error=str(exc))
                continue
            yield self._parse(page, url, html, overrides.get(page.get("domain", ""), {}))

    def _parse(
        self, page: dict[str, Any], url: str, html: str, override: dict[str, Any]
    ) -> RawCompany:
        soup = BeautifulSoup(html, "lxml")
        selector = override.get("job_link_selector")
        anchors = soup.select(selector) if selector else soup.find_all("a", href=True)

        jobs: list[RawJob] = []
        seen: set[str] = set()
        for a in anchors:
            raw_href = a.get("href", "")
            href = raw_href.strip() if isinstance(raw_href, str) else ""
            text = " ".join(a.get_text(" ", strip=True).split())
            if not href or not text or len(text) < 4:
                continue
            if not selector and not (_JOB_HREF.search(href) and _TITLE_HINT.search(text)):
                continue
            absolute = urljoin(url, href)
            if absolute in seen:
                continue
            seen.add(absolute)
            jobs.append(RawJob(title=text[:300], url=absolute, raw={"source_page": url}))

        domain = page.get("domain") or urlsplit(url).netloc
        return RawCompany(
            name=page.get("company") or domain,
            source_key=self.key,
            external_id=domain,
            source_url=url,
            website=f"https://{domain}" if domain else None,
            domain=domain or None,
            careers_url=url,
            jobs=jobs,
            raw={"page_url": url, "job_count": len(jobs)},
        )
