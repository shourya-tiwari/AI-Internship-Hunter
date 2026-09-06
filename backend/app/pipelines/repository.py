"""Persistence for pipeline run records."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.pagination import PageParams, apply_sort, paginate
from app.core.responses import PageMeta
from app.pipelines.models import PipelineRun, RunStatus, StageRun

_SORTABLE = {"started_at": PipelineRun.started_at, "kind": PipelineRun.kind}


@dataclass(slots=True)
class RunFilters:
    kind: str | None = None
    status: str | None = None
    started_after: datetime | None = None


class PipelineRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, *, kind: str, trigger: str, correlation_id: str | None) -> PipelineRun:
        run = PipelineRun(
            id=uuid.uuid4(),
            kind=kind,
            trigger=trigger,
            correlation_id=correlation_id,
            status=RunStatus.RUNNING,
            stats={},
        )
        self._session.add(run)
        self._session.flush()
        return run

    def get(self, run_id: uuid.UUID) -> PipelineRun | None:
        return self._session.scalar(
            select(PipelineRun)
            .where(PipelineRun.id == run_id)
            .options(selectinload(PipelineRun.stage_runs))
        )

    def _query(self, filters: RunFilters) -> Select[tuple[PipelineRun]]:
        stmt = select(PipelineRun).options(selectinload(PipelineRun.stage_runs))
        if filters.kind:
            stmt = stmt.where(PipelineRun.kind == filters.kind)
        if filters.status:
            stmt = stmt.where(PipelineRun.status == filters.status)
        if filters.started_after:
            stmt = stmt.where(PipelineRun.started_at >= filters.started_after)
        return stmt

    def list_page(
        self, filters: RunFilters, params: PageParams
    ) -> tuple[list[PipelineRun], PageMeta]:
        stmt = apply_sort(self._query(filters), params.sort or "-started_at", _SORTABLE)
        return paginate(self._session, stmt, params)

    def cancel(self, run: PipelineRun) -> None:
        if run.status == RunStatus.RUNNING:
            run.status = RunStatus.CANCELLED
            run.finished_at = func.now()
            self._session.flush()

    def last_stage_per_provider(self) -> dict[str, StageRun]:
        """Most recent ``provider:*`` stage_run keyed by provider key."""
        rows = self._session.scalars(
            select(StageRun)
            .where(StageRun.name.like("provider:%"))
            .order_by(StageRun.started_at.desc())
        ).all()
        latest: dict[str, StageRun] = {}
        for row in rows:
            key = row.name.split(":", 1)[1]
            latest.setdefault(key, row)
        return latest
