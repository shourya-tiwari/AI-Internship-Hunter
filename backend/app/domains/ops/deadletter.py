"""Dead-letter queue for exhausted Celery tasks (M11, ADR-033).

A task that fails after all its retries calls :meth:`DeadLetterService.record`
from its ``on_failure`` hook. The operator inspects the queue at
``GET /admin/dead-letters`` and either requeues a row (re-dispatches the same
task with the same args) or discards it. Requeue/discard hard-deletes the row so
the queue only ever holds *unhandled* failures.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.domains.ops.models import DeadLetterTask

logger = get_logger(__name__)

#: task name -> a callable that re-dispatches it from a stored (args, kwargs)
_REQUEUE_DISPATCH: dict[str, Any] = {}


def register_requeue(task_name: str, dispatch: Any) -> None:
    _REQUEUE_DISPATCH[task_name] = dispatch


@dataclass(slots=True)
class DeadLetterRow:
    id: str
    task_name: str
    task_id: str | None
    task_args: list[Any]
    task_kwargs: dict[str, Any]
    error: str
    retries: int
    status: str
    correlation_id: str | None
    created_at: datetime
    handled_at: datetime | None


class DeadLetterService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self,
        *,
        task_name: str,
        task_id: str | None,
        args: list[Any],
        kwargs: dict[str, Any],
        error: str,
        traceback: str | None,
        retries: int,
        correlation_id: str | None,
    ) -> DeadLetterTask:
        row = DeadLetterTask(
            task_name=task_name,
            task_id=task_id,
            args=list(args),
            kwargs=dict(kwargs),
            error=error[:4000],
            traceback=(traceback or "")[:16000] or None,
            retries=retries,
            correlation_id=correlation_id,
        )
        self._session.add(row)
        self._session.flush()
        logger.warning("task_dead_lettered", task=task_name, dlq_id=str(row.id), error=error[:200])
        return row

    def list_tasks(self, *, status: str | None = None, limit: int = 100) -> list[DeadLetterRow]:
        stmt = select(DeadLetterTask).order_by(DeadLetterTask.created_at.desc()).limit(limit)
        if status:
            stmt = stmt.where(DeadLetterTask.status == status)
        return [_to_row(r) for r in self._session.scalars(stmt)]

    def get(self, dlq_id: uuid.UUID) -> DeadLetterRow:
        row = self._session.get(DeadLetterTask, dlq_id)
        if row is None:
            raise NotFoundError(f"no dead-letter task {dlq_id}")
        return _to_row(row)

    def count_pending(self) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(DeadLetterTask)
                .where(DeadLetterTask.status == "pending")
            )
            or 0
        )

    def requeue(self, dlq_id: uuid.UUID) -> str:
        row = self._session.get(DeadLetterTask, dlq_id)
        if row is None:
            raise NotFoundError(f"no dead-letter task {dlq_id}")
        dispatch = _REQUEUE_DISPATCH.get(row.task_name)
        if dispatch is None:
            raise NotFoundError(f"task {row.task_name!r} cannot be requeued (no dispatcher)")
        dispatch(*row.args, **row.kwargs)
        row.status = "requeued"
        row.handled_at = datetime.now(UTC)
        self._session.flush()
        self._session.delete(row)
        self._session.flush()
        logger.info("task_requeued", task=row.task_name, dlq_id=str(dlq_id))
        return row.task_name

    def discard(self, dlq_id: uuid.UUID) -> None:
        row = self._session.get(DeadLetterTask, dlq_id)
        if row is None:
            raise NotFoundError(f"no dead-letter task {dlq_id}")
        self._session.delete(row)
        self._session.flush()
        logger.info("task_discarded", task=row.task_name, dlq_id=str(dlq_id))


def _to_row(r: DeadLetterTask) -> DeadLetterRow:
    return DeadLetterRow(
        id=str(r.id),
        task_name=r.task_name,
        task_id=r.task_id,
        task_args=r.args,
        task_kwargs=r.kwargs,
        error=r.error,
        retries=r.retries,
        status=r.status,
        correlation_id=r.correlation_id,
        created_at=r.created_at,
        handled_at=r.handled_at,
    )
