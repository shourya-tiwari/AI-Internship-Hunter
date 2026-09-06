"""Greenhouse job-board provider.

Public JSON API, no auth: ``https://boards-api.greenhouse.io/v1/boards/{token}``.
Config: ``{"boards": ["stripe", "airbnb", ...]}`` (board tokens).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime

from app.core.logging import get_logger
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany, RawJob
from app.integrations.sources.registry import register

logger = get_logger(__name__)

_API = "https://boards-api.greenhouse.io/v1/boards"


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@register
class GreenhouseProvider(BaseProvider):
    key = "greenhouse"
    kind = "ats"
    requires_config = ("boards",)

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        for token in ctx.config.get("boards", []):
            try:
                yield await self._board(ctx, str(token))
            except Exception as exc:  # a bad token shouldn't sink the others
                logger.warning("greenhouse_board_failed", board=token, error=str(exc))

    async def _board(self, ctx: DiscoveryContext, token: str) -> RawCompany:
        meta = await ctx.client.get_json(f"{_API}/{token}", check_robots=False)
        payload = await ctx.client.get_json(f"{_API}/{token}/jobs?content=true", check_robots=False)

        jobs = [
            RawJob(
                title=job["title"],
                url=job.get("absolute_url", ""),
                location=(job.get("location") or {}).get("name"),
                description=job.get("content"),
                posted_at=_parse_dt(job.get("updated_at")),
                ats_provider="greenhouse",
                ats_job_id=str(job["id"]),
                raw={"id": job.get("id"), "requisition_id": job.get("requisition_id")},
            )
            for job in payload.get("jobs", [])
            if job.get("absolute_url")
        ]
        return RawCompany(
            name=meta.get("name") or token.replace("-", " ").title(),
            source_key=self.key,
            external_id=token,
            source_url=f"https://boards.greenhouse.io/{token}",
            careers_url=f"https://boards.greenhouse.io/{token}",
            jobs=jobs,
            raw={"board_token": token},
        )
