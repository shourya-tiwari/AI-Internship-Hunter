"""VC portfolio-page provider (config-driven extractors).

Config::

    {
      "funds": [
        {
          "key": "accel",
          "url": "https://www.accel.com/companies",
          "extractor": {
            "type": "css",
            "row": ".portfolio-item",
            "name": ".portfolio-item__name",
            "link": "a"          # optional; href -> website
          }
        },
        {
          "key": "somefund",
          "url": "https://api.somefund.com/portfolio.json",
          "extractor": {"type": "json", "path": "companies", "name": "name", "link": "url"}
        }
      ]
    }

Yields companies only (no jobs). Per-fund failures are isolated.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.core.logging import get_logger
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany
from app.integrations.sources.registry import register

logger = get_logger(__name__)


def _dig(obj: Any, path: str) -> Any:
    for part in filter(None, path.split(".")):
        obj = obj.get(part) if isinstance(obj, dict) else None
    return obj


@register
class VcPortfolioProvider(BaseProvider):
    key = "vc_portfolio"
    kind = "portfolio"
    requires_config = ("funds",)

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        for fund in ctx.config.get("funds", []):
            url, extractor = fund.get("url"), fund.get("extractor", {})
            fund_key = fund.get("key", "fund")
            if not url or not extractor:
                continue
            try:
                if extractor.get("type") == "json":
                    rows = await self._json_rows(ctx, url, extractor)
                else:
                    rows = await self._css_rows(ctx, url, extractor)
            except Exception as exc:
                logger.warning("vc_portfolio_failed", fund=fund_key, error=str(exc))
                continue

            for name, link in rows:
                if not name:
                    continue
                yield RawCompany(
                    name=name.strip()[:200],
                    source_key=self.key,
                    external_id=f"{fund_key}:{name.strip().lower()}",
                    source_url=url,
                    website=link or None,
                    raw={"fund": fund_key},
                )

    async def _json_rows(
        self, ctx: DiscoveryContext, url: str, extractor: dict[str, Any]
    ) -> list[tuple[str, str | None]]:
        payload = await ctx.client.get_json(url)
        items = _dig(payload, extractor.get("path", "")) or payload
        name_key, link_key = extractor.get("name", "name"), extractor.get("link")
        rows: list[tuple[str, str | None]] = []
        for item in items if isinstance(items, list) else []:
            rows.append((str(item.get(name_key, "")), item.get(link_key) if link_key else None))
        return rows

    async def _css_rows(
        self, ctx: DiscoveryContext, url: str, extractor: dict[str, Any]
    ) -> list[tuple[str, str | None]]:
        soup = BeautifulSoup(await ctx.client.get_text(url), "lxml")
        rows: list[tuple[str, str | None]] = []
        for row in soup.select(extractor.get("row", "")):
            name_el = row.select_one(extractor["name"]) if extractor.get("name") else row
            name = name_el.get_text(" ", strip=True) if name_el else ""
            link: str | None = None
            if link_sel := extractor.get("link"):
                a = row.select_one(link_sel)
                href = a.get("href") if a else None
                if isinstance(href, str):
                    link = urljoin(url, href)
            rows.append((name, link))
        return rows
