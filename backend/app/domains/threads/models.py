"""ORM models for `threads` + `inbound_messages` (DATABASE.md section 5, M8)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.domains.threads.enums import CLOSED_REASONS, SENTIMENTS

_STATUS = "'active', 'awaiting_reply', 'replied', 'closed'"


class Thread(Base):
    __tablename__ = "threads"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS})", name="status"),
        CheckConstraint(
            f"sentiment IN ({', '.join(repr(v) for v in SENTIMENTS)})", name="sentiment"
        ),
        CheckConstraint(
            f"closed_reason IS NULL OR closed_reason IN "
            f"({', '.join(repr(v) for v in CLOSED_REASONS)})",
            name="closed_reason",
        ),
        Index("uq_threads_gmail_thread_id", "gmail_thread_id", unique=True),
        Index("ix_threads_status_next_followup_at", "status", "next_followup_at"),
        Index("ix_threads_company_id", "company_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL")
    )
    gmail_thread_id: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'awaiting_reply'")
    )
    sentiment: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'unknown'"))
    followups_sent: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    max_followups: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("2"))
    next_followup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_outbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_reason: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class InboundMessage(Base):
    __tablename__ = "inbound_messages"
    __table_args__ = (
        Index("uq_inbound_messages_gmail_message_id", "gmail_message_id", unique=True),
        Index("ix_inbound_messages_thread_id_received_at", "thread_id", "received_at"),
        Index(
            "ix_inbound_messages_unprocessed",
            "processed_at",
            postgresql_where=text("processed_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("threads.id", ondelete="CASCADE"), nullable=False
    )
    gmail_message_id: Mapped[str] = mapped_column(Text, nullable=False)
    from_email: Mapped[str | None] = mapped_column(CITEXT)
    subject: Mapped[str | None] = mapped_column(Text)
    snippet: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_auto_reply: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    intent: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
