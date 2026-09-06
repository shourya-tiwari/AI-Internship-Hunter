"""Pipeline stage primitives (ARCHITECTURE.md section 4).

A stage run is recorded in ``pipeline_runs`` / ``stage_runs`` regardless of who
triggered it (n8n, UI, CLI). :class:`RunTracker` owns those rows; individual
sub-steps (one per discovery provider) are tracked with :meth:`RunTracker.stage`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.pipelines.models import PipelineRun, RunStatus, StageRun

logger = get_logger(__name__)


class RunCancelled(RuntimeError):
    """Raised when a pipeline run has been cancelled mid-flight."""


@dataclass(slots=True)
class StageOutcome:
    stats: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


class RunTracker:
    """Manages one ``pipeline_runs`` row and its ``stage_runs``.

    The row must already exist (created by the API/CLI before the work starts) so a
    caller can return its id immediately and poll.
    """

    def __init__(self, session: Session, run: PipelineRun) -> None:
        self._session = session
        self.run = run

    @property
    def cancelled(self) -> bool:
        self._session.refresh(self.run, ["status"])
        return self.run.status == RunStatus.CANCELLED

    def ensure_not_cancelled(self) -> None:
        if self.cancelled:
            raise RunCancelled(str(self.run.id))

    @contextmanager
    def stage(self, name: str) -> Iterator[StageOutcome]:
        stage = StageRun(pipeline_run_id=self.run.id, name=name, status=RunStatus.RUNNING)
        self._session.add(stage)
        self._session.flush()
        outcome = StageOutcome()
        try:
            yield outcome
        except Exception as exc:  # a failing provider must not sink the run
            stage.status = RunStatus.FAILED
            stage.error = f"{type(exc).__name__}: {exc}"
            logger.warning("stage_failed", stage=name, error=stage.error)
        else:
            stage.status = RunStatus.PARTIAL if outcome.errors else RunStatus.SUCCESS
            stage.error = "; ".join(outcome.errors) or None
        finally:
            stage.stats = dict(outcome.stats)
            stage.finished_at = datetime.now(UTC)
            self._session.flush()

    def finalize(self, stats: dict[str, Any], *, next_stages: list[str] | None = None) -> None:
        stage_statuses = [s.status for s in self.run.stage_runs]
        if not stage_statuses:
            status = RunStatus.SUCCESS
        elif all(s == RunStatus.FAILED for s in stage_statuses):
            status = RunStatus.FAILED
        elif any(s in (RunStatus.FAILED, RunStatus.PARTIAL) for s in stage_statuses):
            status = RunStatus.PARTIAL
        else:
            status = RunStatus.SUCCESS

        if self.run.status == RunStatus.CANCELLED:
            status = RunStatus.CANCELLED

        final_stats = dict(stats)
        if next_stages:
            final_stats["next"] = next_stages
        self.run.status = status
        self.run.stats = final_stats
        self.run.finished_at = datetime.now(UTC)
        self._session.flush()

    def fail(self, error: str) -> None:
        self.run.status = RunStatus.FAILED
        self.run.error = error
        self.run.finished_at = datetime.now(UTC)
        self._session.flush()


def new_run(
    session: Session, *, kind: str, trigger: str, correlation_id: str | None = None
) -> PipelineRun:
    run = PipelineRun(
        id=uuid.uuid4(),
        kind=kind,
        trigger=trigger,
        correlation_id=correlation_id,
        status=RunStatus.RUNNING,
        stats={},
    )
    session.add(run)
    session.flush()
    return run
