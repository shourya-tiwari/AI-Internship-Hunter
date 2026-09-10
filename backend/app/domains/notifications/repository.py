"""Persistence for the notifications domain."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, apply_sort, paginate
from app.core.responses import PageMeta
from app.domains.notifications.enums import DELIVERABLE, NotificationStatus
from app.domains.notifications.models import Notification

_SORTABLE = {
    "created_at": Notification.created_at,
    "sent_at": Notification.sent_at,
}


@dataclass(slots=True)
class NotificationFilters:
    status: str | None = None
    channel: str | None = None
    event_type: str | None = None


class NotificationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, notification_id: uuid.UUID) -> Notification | None:
        return self._session.get(Notification, notification_id)

    def add(self, row: Notification) -> Notification:
        self._session.add(row)
        self._session.flush()
        return row

    def _filtered(self, f: NotificationFilters) -> Select[tuple[Notification]]:
        stmt = select(Notification)
        if f.status:
            stmt = stmt.where(Notification.status == f.status)
        if f.channel:
            stmt = stmt.where(Notification.channel == f.channel)
        if f.event_type:
            stmt = stmt.where(Notification.event_type == f.event_type)
        return stmt

    def list_page(
        self, f: NotificationFilters, params: PageParams
    ) -> tuple[list[Notification], PageMeta]:
        stmt = apply_sort(self._filtered(f), params.sort or "-created_at", _SORTABLE)
        return paginate(self._session, stmt, params)

    def due(self, *, now: datetime, limit: int = 50) -> list[Notification]:
        stmt = (
            select(Notification)
            .where(
                Notification.status.in_(DELIVERABLE),
                (Notification.next_attempt_at.is_(None)) | (Notification.next_attempt_at <= now),
            )
            .order_by(Notification.created_at.asc())
            .limit(limit)
        )
        return list(self._session.scalars(stmt).all())

    def recent_duplicate(
        self, *, event_type: str, channel: str, dedup: str, since: datetime
    ) -> Notification | None:
        stmt = (
            select(Notification)
            .where(
                Notification.event_type == event_type,
                Notification.channel == channel,
                Notification.status != NotificationStatus.FAILED.value,
                Notification.created_at >= since,
                Notification.payload["dedup"].astext == dedup,
            )
            .limit(1)
        )
        return self._session.scalars(stmt).first()
