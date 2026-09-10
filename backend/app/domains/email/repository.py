"""Persistence for the email-delivery domain."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, apply_sort, paginate
from app.core.responses import PageMeta
from app.domains.email.enums import COOLDOWN_REPLY_PAUSE, EventType, QueueStatus
from app.domains.email.models import EmailEvent, EmailQueue, OAuthToken

_LIVE = (
    QueueStatus.SCHEDULED.value,
    QueueStatus.SENDING.value,
    QueueStatus.WAITING_COOLDOWN.value,
)
_ACTIVE_SEND = (QueueStatus.SCHEDULED.value, QueueStatus.SENDING.value)

_SORTABLE = {
    "created_at": EmailQueue.created_at,
    "scheduled_for": EmailQueue.scheduled_for,
    "priority": EmailQueue.priority,
    "sent_at": EmailQueue.sent_at,
}


@dataclass(slots=True)
class QueueFilters:
    status: QueueStatus | None = None
    mode: str | None = None
    company_id: uuid.UUID | None = None
    scheduled_before: datetime | None = None
    scheduled_after: datetime | None = None


class EmailQueueRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, queue_id: uuid.UUID) -> EmailQueue | None:
        return self._session.get(EmailQueue, queue_id)

    def by_message(self, outreach_message_id: uuid.UUID) -> EmailQueue | None:
        return self._session.scalars(
            select(EmailQueue).where(EmailQueue.outreach_message_id == outreach_message_id)
        ).first()

    def add(self, row: EmailQueue) -> EmailQueue:
        self._session.add(row)
        self._session.flush()
        return row

    def _filtered(self, f: QueueFilters) -> Select[tuple[EmailQueue]]:
        stmt = select(EmailQueue)
        if f.status is not None:
            stmt = stmt.where(EmailQueue.status == f.status.value)
        if f.mode is not None:
            stmt = stmt.where(EmailQueue.mode == f.mode)
        if f.company_id is not None:
            stmt = stmt.where(EmailQueue.company_id == f.company_id)
        if f.scheduled_before is not None:
            stmt = stmt.where(EmailQueue.scheduled_for <= f.scheduled_before)
        if f.scheduled_after is not None:
            stmt = stmt.where(EmailQueue.scheduled_for >= f.scheduled_after)
        return stmt

    def list_page(self, f: QueueFilters, params: PageParams) -> tuple[list[EmailQueue], PageMeta]:
        stmt = apply_sort(self._filtered(f), params.sort or "-created_at", _SORTABLE)
        return paginate(self._session, stmt, params)

    def counts_by_status(self) -> dict[str, int]:
        rows = self._session.execute(
            select(EmailQueue.status, func.count()).group_by(EmailQueue.status)
        ).all()
        return dict(rows)  # type: ignore[arg-type]

    def due_rows_locked(self, *, now: datetime, limit: int) -> list[EmailQueue]:
        """Scheduled rows whose time has come, locked FOR UPDATE SKIP LOCKED."""
        stmt = (
            select(EmailQueue)
            .where(
                EmailQueue.status == QueueStatus.SCHEDULED.value,
                EmailQueue.scheduled_for.is_not(None),
                EmailQueue.scheduled_for <= now,
            )
            .order_by(
                EmailQueue.force_send.desc(),
                EmailQueue.priority.asc(),
                EmailQueue.scheduled_for.asc(),
            )
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list(self._session.scalars(stmt).all())

    def has_live_row(
        self, company_id: uuid.UUID, *, exclude_message_id: uuid.UUID | None = None
    ) -> bool:
        stmt = (
            select(func.count())
            .select_from(EmailQueue)
            .where(EmailQueue.company_id == company_id, EmailQueue.status.in_(_LIVE))
        )
        if exclude_message_id is not None:
            stmt = stmt.where(EmailQueue.outreach_message_id != exclude_message_id)
        return bool(self._session.scalar(stmt))

    def promotable_cooldown_rows(self, *, now: datetime) -> list[EmailQueue]:
        """`waiting_cooldown` rows eligible for auto-promotion.

        Excludes ``reply_pause`` (needs explicit ``/threads/{id}/resume-queue``) and
        rows whose company is ``queue_paused`` or still inside its cooldown window.
        """
        from app.domains.companies.models import Company

        stmt = (
            select(EmailQueue)
            .join(Company, Company.id == EmailQueue.company_id)
            .where(
                EmailQueue.status == QueueStatus.WAITING_COOLDOWN.value,
                EmailQueue.cooldown_reason != COOLDOWN_REPLY_PAUSE,
                Company.queue_paused.is_(False),
                (Company.cooldown_until.is_(None)) | (Company.cooldown_until <= now),
            )
            .order_by(EmailQueue.priority.asc(), EmailQueue.scheduled_for.asc().nullsfirst())
        )
        return list(self._session.scalars(stmt).all())

    def company_has_active_send(self, company_id: uuid.UUID) -> bool:
        return bool(
            self._session.scalar(
                select(func.count())
                .select_from(EmailQueue)
                .where(
                    EmailQueue.company_id == company_id,
                    EmailQueue.status.in_(_ACTIVE_SEND),
                )
            )
        )

    def non_terminal_rows_for_company(self, company_id: uuid.UUID) -> list[EmailQueue]:
        from app.domains.email.enums import NON_TERMINAL

        return list(
            self._session.scalars(
                select(EmailQueue).where(
                    EmailQueue.company_id == company_id,
                    EmailQueue.status.in_([s.value for s in NON_TERMINAL]),
                )
            ).all()
        )

    # -- events ---------------------------------------------------------------
    def add_event(
        self, queue_id: uuid.UUID, event_type: EventType, payload: dict[str, object] | None = None
    ) -> EmailEvent:
        event = EmailEvent(email_queue_id=queue_id, type=event_type.value, payload=payload or {})
        self._session.add(event)
        self._session.flush()
        return event

    def events_for(self, queue_id: uuid.UUID) -> list[EmailEvent]:
        return list(
            self._session.scalars(
                select(EmailEvent)
                .where(EmailEvent.email_queue_id == queue_id)
                .order_by(EmailEvent.occurred_at.asc(), EmailEvent.id.asc())
            ).all()
        )

    # -- sent-count aggregation (from the audit trail) ----------------------
    def _sent_since(self, since: datetime) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(EmailEvent)
                .where(EmailEvent.type == EventType.SENT.value, EmailEvent.occurred_at >= since)
            )
            or 0
        )

    def sent_today(self, *, tz_now_start: datetime) -> int:
        return self._sent_since(tz_now_start)

    def sent_this_hour(self, *, now: datetime) -> int:
        return self._sent_since(now.replace(minute=0, second=0, microsecond=0))

    def first_send_at(self) -> datetime | None:
        return self._session.scalar(
            select(func.min(EmailEvent.occurred_at)).where(EmailEvent.type == EventType.SENT.value)
        )

    def next_scheduled_at(self) -> datetime | None:
        return self._session.scalar(
            select(func.min(EmailQueue.scheduled_for)).where(
                EmailQueue.status == QueueStatus.SCHEDULED.value
            )
        )


class OAuthTokenRepository:
    PROVIDER = "google"

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self) -> OAuthToken | None:
        return self._session.get(OAuthToken, self.PROVIDER)

    def upsert(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        scope: str,
        email_address: str | None,
        expires_at: datetime,
    ) -> OAuthToken:
        row = self.get()
        if row is None:
            row = OAuthToken(provider=self.PROVIDER)
            self._session.add(row)
        row.access_token = access_token
        if refresh_token:
            row.refresh_token = refresh_token
        row.scope = scope
        if email_address:
            row.email_address = email_address
        row.expires_at = expires_at
        row.updated_at = datetime.now(UTC)
        self._session.flush()
        return row

    def delete(self) -> None:
        row = self.get()
        if row is not None:
            self._session.delete(row)
            self._session.flush()


def day_start_in_tz(now: datetime, tz: object) -> datetime:
    local = now.astimezone(tz)  # type: ignore[arg-type]
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def backoff_delay(attempts: int, *, base_seconds: int) -> timedelta:
    return timedelta(seconds=min(base_seconds * (2 ** max(0, attempts - 1)), 6 * 3600))
