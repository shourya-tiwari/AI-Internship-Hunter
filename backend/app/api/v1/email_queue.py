"""Email-queue endpoints (API_SPEC.md section 4.6, M6).

Delivery lifecycle for approved outreach: list / inspect (with the audit trail),
reschedule / reorder, cancel, retry a failure, force an immediate send, and the
global emergency stop. The actual sending is done by the Beat dispatcher
(``workers.drain_email_queue``); ``send-now`` just marks the row and nudges Beat.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, list_envelope
from app.core.responses import Envelope, ListEnvelope
from app.core.security import Principal, require_owner, require_owner_or_service
from app.domains.email.enums import QueueStatus, SendMode
from app.domains.email.oauth_service import OAuthTokenService
from app.domains.email.repository import QueueFilters
from app.domains.email.schemas import (
    BulkEnqueueRequest,
    CancelRequest,
    EmailQueueDetail,
    EmailQueueRead,
    QueueStatusSummary,
    ReorderRequest,
    RescheduleRequest,
)
from app.domains.email.service import EmailQueueService
from app.workers.tasks import drain_email_queue

router = APIRouter(prefix="/email-queue", tags=["email-queue"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]
OwnerOrServiceDep = Annotated[Principal, Depends(require_owner_or_service)]
PageDep = Annotated[PageParams, Depends(PageParams.as_dependency)]


def _filters(
    status_: QueueStatus | None = Query(None, alias="status"),
    mode: SendMode | None = Query(None),
    company_id: uuid.UUID | None = Query(None),
    scheduled_before: datetime | None = Query(None),
    scheduled_after: datetime | None = Query(None),
) -> QueueFilters:
    return QueueFilters(
        status=status_,
        mode=mode.value if mode else None,
        company_id=company_id,
        scheduled_before=scheduled_before,
        scheduled_after=scheduled_after,
    )


@router.get("", response_model=ListEnvelope[EmailQueueRead])
def list_queue(
    _: OwnerDep,
    session: DbDep,
    filters: Annotated[QueueFilters, Depends(_filters)],
    params: PageDep,
) -> ListEnvelope[EmailQueueRead]:
    items, meta = EmailQueueService(session).list_rows(filters, params)
    return list_envelope(items, meta)


@router.get("/status", response_model=Envelope[QueueStatusSummary])
def queue_status(_: OwnerDep, session: DbDep) -> Envelope[QueueStatusSummary]:
    connected = OAuthTokenService(session).connection().connected
    return Envelope(data=EmailQueueService(session).status_summary(gmail_connected=connected))


@router.post("/pause", response_model=Envelope[QueueStatusSummary])
def pause_sending(_: OwnerDep, session: DbDep) -> Envelope[QueueStatusSummary]:
    svc = EmailQueueService(session)
    svc.set_global_pause(True)
    connected = OAuthTokenService(session).connection().connected
    return Envelope(data=svc.status_summary(gmail_connected=connected))


@router.post("/resume", response_model=Envelope[QueueStatusSummary])
def resume_sending(_: OwnerDep, session: DbDep) -> Envelope[QueueStatusSummary]:
    svc = EmailQueueService(session)
    svc.set_global_pause(False)
    connected = OAuthTokenService(session).connection().connected
    session.commit()
    drain_email_queue.delay()
    return Envelope(data=svc.status_summary(gmail_connected=connected))


@router.post("/bulk-enqueue", response_model=Envelope[dict[str, Any]])
def bulk_enqueue(
    payload: BulkEnqueueRequest, principal: OwnerOrServiceDep, session: DbDep
) -> Envelope[dict[str, Any]]:
    """Bulk Automation mode: enqueue every eligible `approved` email draft with a
    spread schedule. `dry_run` returns the projected timeline without writing."""
    result = EmailQueueService(session).bulk_enqueue(
        company_ids=payload.company_ids, dry_run=payload.dry_run
    )
    if not payload.dry_run:
        session.commit()
        drain_email_queue.delay()
    return Envelope(data=result)


@router.post("/reorder", response_model=Envelope[list[EmailQueueRead]])
def reorder_queue(
    payload: ReorderRequest, _: OwnerDep, session: DbDep
) -> Envelope[list[EmailQueueRead]]:
    rows = EmailQueueService(session).reorder(payload.ordered_ids)
    return Envelope(data=[EmailQueueRead.model_validate(r, from_attributes=True) for r in rows])


@router.get("/{queue_id}", response_model=Envelope[EmailQueueDetail])
def get_queue_row(queue_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[EmailQueueDetail]:
    return Envelope(data=EmailQueueService(session).get_detail(queue_id))


@router.post("/{queue_id}/approve", response_model=Envelope[EmailQueueRead])
def approve_queue_row(queue_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[EmailQueueRead]:
    row = EmailQueueService(session).approve(queue_id)
    return Envelope(data=EmailQueueRead.model_validate(row, from_attributes=True))


@router.post("/{queue_id}/send-now", response_model=Envelope[EmailQueueRead])
def send_now(queue_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[EmailQueueRead]:
    row = EmailQueueService(session).send_now(queue_id)
    session.commit()
    drain_email_queue.delay()
    return Envelope(data=EmailQueueRead.model_validate(row, from_attributes=True))


@router.post("/{queue_id}/cancel", response_model=Envelope[EmailQueueRead])
def cancel_queue_row(
    queue_id: uuid.UUID, payload: CancelRequest, _: OwnerDep, session: DbDep
) -> Envelope[EmailQueueRead]:
    row = EmailQueueService(session).cancel(queue_id, payload.reason)
    return Envelope(data=EmailQueueRead.model_validate(row, from_attributes=True))


@router.post("/{queue_id}/retry", response_model=Envelope[EmailQueueRead])
def retry_queue_row(queue_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[EmailQueueRead]:
    row = EmailQueueService(session).retry(queue_id)
    session.commit()
    drain_email_queue.delay()
    return Envelope(data=EmailQueueRead.model_validate(row, from_attributes=True))


@router.patch("/{queue_id}", response_model=Envelope[EmailQueueRead])
def reschedule_queue_row(
    queue_id: uuid.UUID, payload: RescheduleRequest, _: OwnerDep, session: DbDep
) -> Envelope[EmailQueueRead]:
    row = EmailQueueService(session).reschedule(
        queue_id, scheduled_for=payload.scheduled_for, priority=payload.priority
    )
    return Envelope(data=EmailQueueRead.model_validate(row, from_attributes=True))
