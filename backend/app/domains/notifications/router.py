"""HTTP routes for notifications (owner only, API_SPEC.md section 4.13, M9)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, list_envelope
from app.core.responses import Envelope, ListEnvelope
from app.core.security import Principal, require_owner
from app.domains.notifications.repository import NotificationFilters
from app.domains.notifications.schemas import (
    NotificationRead,
    TestNotificationRequest,
    TestNotificationResult,
)
from app.domains.notifications.service import NotificationService

router = APIRouter(prefix="/notifications", tags=["notifications"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]
PageDep = Annotated[PageParams, Depends(PageParams.as_dependency)]


def _filters(
    status_: str | None = Query(None, alias="status"),
    channel: str | None = Query(None),
    event_type: str | None = Query(None),
) -> NotificationFilters:
    return NotificationFilters(status=status_, channel=channel, event_type=event_type)


@router.get("", response_model=ListEnvelope[NotificationRead])
def list_notifications(
    _: OwnerDep,
    session: DbDep,
    filters: Annotated[NotificationFilters, Depends(_filters)],
    params: PageDep,
) -> ListEnvelope[NotificationRead]:
    items, meta = NotificationService(session).list_notifications(filters, params)
    return list_envelope(items, meta)


@router.post(":test", response_model=Envelope[TestNotificationResult])
async def test_notification(
    payload: TestNotificationRequest, _: OwnerDep, session: DbDep
) -> Envelope[TestNotificationResult]:
    ok, error = await NotificationService(session).send_test(payload.channel.value)
    return Envelope(data=TestNotificationResult(channel=payload.channel, delivered=ok, error=error))


@router.get("/{notification_id}", response_model=Envelope[NotificationRead])
def get_notification(
    notification_id: uuid.UUID, _: OwnerDep, session: DbDep
) -> Envelope[NotificationRead]:
    return Envelope(data=NotificationService(session).get(notification_id))


@router.post("/{notification_id}/retry", response_model=Envelope[NotificationRead])
def retry_notification(
    notification_id: uuid.UUID, _: OwnerDep, session: DbDep
) -> Envelope[NotificationRead]:
    """Re-queue a failed notification; the Beat delivery loop picks it up next tick."""
    return Envelope(data=NotificationService(session).retry(notification_id))


@router.post("/{notification_id}/resend", response_model=Envelope[NotificationRead])
def resend_notification(
    notification_id: uuid.UUID, _: OwnerDep, session: DbDep
) -> Envelope[NotificationRead]:
    """Clone a notification (even a `sent` one) as a fresh `pending` row."""
    return Envelope(data=NotificationService(session).resend(notification_id))
