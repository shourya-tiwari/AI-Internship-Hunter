"""Ashby job-board provider.

Public posting API, no auth:
``https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=false``.
Config: ``{"boards": ["board-name", ...]}``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime

from app.core.logging import get_logger
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany, RawJob
from app.integrations.sources.registry import register

logger = get_logger(__name__)

_API = "https://api.ashbyhq.com/posting-api/job-board"


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@register
class AshbyProvider(BaseProvider):
    key = "ashby"
    kind = "ats"
    requires_config = ("boards",)

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        for board in ctx.config.get("boards", []):
            try:
                yield await self._board(ctx, str(board))
            except Exception as exc:
                logger.warning("ashby_board_failed", board=board, error=str(exc))

    async def _board(self, ctx: DiscoveryContext, board: str) -> RawCompany:
        payload = await ctx.client.get_json(f"{_API}/{board}", check_robots=False)

        jobs = [
            RawJob(
                title=job.get("title", ""),
                url=job.get("jobUrl") or job.get("applyUrl", ""),
                location=job.get("location"),
                is_remote=job.get("isRemote"),
                employment_type=(job.get("employmentType") or "").lower() or None,
                description=job.get("descriptionPlain") or job.get("descriptionHtml"),
                posted_at=_parse_dt(job.get("publishedAt")),
                ats_provider="ashby",
                ats_job_id=str(job.get("id")),
                raw={"department": job.get("department"), "team": job.get("team")},
            )
            for job in payload.get("jobs", [])
            if (job.get("jobUrl") or job.get("applyUrl")) and job.get("title")
        ]
        return RawCompany(
            name=payload.get("name") or board.replace("-", " ").title(),
            source_key=self.key,
            external_id=board,
            source_url=f"https://jobs.ashbyhq.com/{board}",
            careers_url=f"https://jobs.ashbyhq.com/{board}",
            jobs=jobs,
            raw={"board": board},
        )
