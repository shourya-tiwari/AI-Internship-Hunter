"""Persistence for the conversation-threading domain."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, apply_sort, paginate
from app.core.responses import PageMeta
from app.domains.threads.enums import ThreadStatus
from app.domains.threads.models import InboundMessage, Thread

_SORTABLE = {
    "created_at": Thread.created_at,
    "updated_at": Thread.updated_at,
    "next_followup_at": Thread.next_followup_at,
    "last_inbound_at": Thread.last_inbound_at,
}


@dataclass(slots=True)
class ThreadFilters:
    status: ThreadStatus | None = None
    sentiment: str | None = None
    company_id: uuid.UUID | None = None
    followup_due_before: datetime | None = None


class ThreadRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, thread_id: uuid.UUID) -> Thread | None:
        return self._session.get(Thread, thread_id)

    def by_gmail_thread(self, gmail_thread_id: str) -> Thread | None:
        return self._session.scalars(
            select(Thread).where(Thread.gmail_thread_id == gmail_thread_id)
        ).first()

    def add(self, thread: Thread) -> Thread:
        self._session.add(thread)
        self._session.flush()
        return thread

    def _filtered(self, f: ThreadFilters) -> Select[tuple[Thread]]:
        stmt = select(Thread)
        if f.status is not None:
            stmt = stmt.where(Thread.status == f.status.value)
        if f.sentiment is not None:
            stmt = stmt.where(Thread.sentiment == f.sentiment)
        if f.company_id is not None:
            stmt = stmt.where(Thread.company_id == f.company_id)
        if f.followup_due_before is not None:
            stmt = stmt.where(
                Thread.next_followup_at.is_not(None),
                Thread.next_followup_at <= f.followup_due_before,
            )
        return stmt

    def list_page(self, f: ThreadFilters, params: PageParams) -> tuple[list[Thread], PageMeta]:
        stmt = apply_sort(self._filtered(f), params.sort or "-updated_at", _SORTABLE)
        return paginate(self._session, stmt, params)

    def followups_due(self, *, now: datetime, limit: int = 100) -> list[Thread]:
        stmt = (
            select(Thread)
            .where(
                Thread.status == ThreadStatus.AWAITING_REPLY.value,
                Thread.next_followup_at.is_not(None),
                Thread.next_followup_at <= now,
            )
            .order_by(Thread.next_followup_at.asc())
            .limit(limit)
        )
        return list(self._session.scalars(stmt).all())

    def closeable(self, *, before: datetime, limit: int = 100) -> list[Thread]:
        stmt = (
            select(Thread)
            .where(
                Thread.status == ThreadStatus.AWAITING_REPLY.value,
                Thread.followups_sent >= Thread.max_followups,
                Thread.next_followup_at.is_(None),
                Thread.last_outbound_at.is_not(None),
                Thread.last_outbound_at <= before,
            )
            .limit(limit)
        )
        return list(self._session.scalars(stmt).all())

    # -- inbound --------------------------------------------------------------
    def inbound_by_gmail_id(self, gmail_message_id: str) -> InboundMessage | None:
        return self._session.scalars(
            select(InboundMessage).where(InboundMessage.gmail_message_id == gmail_message_id)
        ).first()

    def add_inbound(self, msg: InboundMessage) -> InboundMessage:
        self._session.add(msg)
        self._session.flush()
        return msg

    def inbound_for_thread(self, thread_id: uuid.UUID) -> list[InboundMessage]:
        return list(
            self._session.scalars(
                select(InboundMessage)
                .where(InboundMessage.thread_id == thread_id)
                .order_by(InboundMessage.received_at.asc())
            ).all()
        )
