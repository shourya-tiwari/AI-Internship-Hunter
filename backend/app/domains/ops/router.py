"""Ops / admin endpoints (API_SPEC.md section 4.14, M11).

Owner-or-service auth. Covers the dead-letter queue, a JSON diagnostics snapshot,
Prometheus metrics, and GDPR data-subject flows.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.responses import Envelope
from app.core.security import Principal, require_owner, require_owner_or_service
from app.domains.ops.deadletter import DeadLetterService
from app.domains.ops.gdpr import GdprService
from app.domains.ops.metrics import MetricsService
from app.domains.ops.schemas import (
    DeadLetterRead,
    EraseResult,
    GdprExport,
    RequeueResult,
)

router = APIRouter(tags=["ops"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]
OwnerOrServiceDep = Annotated[Principal, Depends(require_owner_or_service)]


# -- dead-letter queue ---------------------------------------------------------
@router.get("/admin/dead-letters", response_model=Envelope[list[DeadLetterRead]])
def list_dead_letters(
    _: OwnerDep,
    session: DbDep,
    status: str | None = Query(None, pattern="^(pending|requeued|discarded)$"),
    limit: int = Query(100, ge=1, le=500),
) -> Envelope[list[DeadLetterRead]]:
    rows = DeadLetterService(session).list_tasks(status=status, limit=limit)
    return Envelope(data=[DeadLetterRead(**asdict(r)) for r in rows])


@router.get("/admin/dead-letters/{dlq_id}", response_model=Envelope[DeadLetterRead])
def get_dead_letter(dlq_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[DeadLetterRead]:
    return Envelope(data=DeadLetterRead(**asdict(DeadLetterService(session).get(dlq_id))))


@router.post("/admin/dead-letters/{dlq_id}/requeue", response_model=Envelope[RequeueResult])
def requeue_dead_letter(dlq_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[RequeueResult]:
    task_name = DeadLetterService(session).requeue(dlq_id)
    return Envelope(data=RequeueResult(requeued=task_name))


@router.delete("/admin/dead-letters/{dlq_id}", status_code=204)
def discard_dead_letter(dlq_id: uuid.UUID, _: OwnerDep, session: DbDep) -> None:
    DeadLetterService(session).discard(dlq_id)


# -- diagnostics + metrics ---------------------------------------------------
@router.get("/admin/diagnostics", response_model=Envelope[dict[str, Any]])
def diagnostics(_: OwnerOrServiceDep, session: DbDep) -> Envelope[dict[str, Any]]:
    from app import __version__

    snap = MetricsService(session).snapshot()
    snap["version"] = __version__
    return Envelope(data=snap)


@router.get("/metrics", response_class=PlainTextResponse)
def metrics(_: OwnerOrServiceDep, session: DbDep) -> PlainTextResponse:
    return PlainTextResponse(
        MetricsService(session).prometheus(), media_type="text/plain; version=0.0.4"
    )


# -- GDPR data-subject flows -----------------------------------------------
@router.get("/gdpr/export", response_model=Envelope[GdprExport])
def gdpr_export(
    _: OwnerDep, session: DbDep, email: str = Query(..., min_length=3)
) -> Envelope[GdprExport]:
    return Envelope(data=GdprExport(**GdprService(session).export(email)))


@router.post("/gdpr/erase", response_model=Envelope[EraseResult])
def gdpr_erase(payload: dict[str, str], _: OwnerDep, session: DbDep) -> Envelope[EraseResult]:
    email = payload.get("email", "").strip()
    if not email:
        from app.core.errors import UnprocessableError

        raise UnprocessableError(detail="email is required")
    return Envelope(data=EraseResult(**GdprService(session).erase(email)))
