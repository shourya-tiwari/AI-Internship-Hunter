"""Gmail integration + email-delivery state (DATABASE.md section 4).

Secrets in ``oauth_tokens`` are Fernet-encrypted at the application layer (M6,
``core/crypto``) before they are written. ``email_queue`` is a state machine
implemented in ``domains/email/service.py`` - never write ``status`` directly
(ADR-019). ``email_events`` is an append-only audit trail.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

_QUEUE_STATUS = (
    "'waiting_approval', 'waiting_cooldown', 'scheduled', 'sending', 'sent', "
    "'failed', 'cancelled', 'replied', 'followup_due', 'closed'"
)


class OAuthToken(Base):
    __tablename__ = "oauth_tokens"

    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    # Ciphertext (Fernet) - never store plaintext tokens.
    access_token: Mapped[str | None] = mapped_column(Text)
    refresh_token: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[str | None] = mapped_column(Text)
    email_address: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class GmailSyncState(Base):
    __tablename__ = "gmail_sync_state"
    __table_args__ = (CheckConstraint("id IS TRUE", name="singleton"),)

    id: Mapped[bool] = mapped_column(Boolean, primary_key=True, default=True)
    history_id: Mapped[str | None] = mapped_column(String(64))
    watch_expiration: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_full_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailQueue(Base):
    __tablename__ = "email_queue"
    __table_args__ = (
        CheckConstraint(f"status IN ({_QUEUE_STATUS})", name="status"),
        CheckConstraint("mode IN ('manual', 'bulk')", name="mode"),
        Index("uq_email_queue_outreach_message_id", "outreach_message_id", unique=True),
        Index("ix_email_queue_status_scheduled_for", "status", "scheduled_for"),
        Index("ix_email_queue_company_id_status", "company_id", "status"),
        Index("ix_email_queue_mode_status", "mode", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    outreach_message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_messages.id", ondelete="CASCADE"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL")
    )
    to_email: Mapped[str] = mapped_column(CITEXT, nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'manual'"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'scheduled'"))
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("100"))
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cooldown_reason: Mapped[str | None] = mapped_column(Text)
    force_send: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("5"))
    gmail_thread_id: Mapped[str | None] = mapped_column(Text)
    gmail_message_id: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EmailEvent(Base):
    __tablename__ = "email_events"
    __table_args__ = (
        Index("ix_email_events_email_queue_id_occurred_at", "email_queue_id", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    email_queue_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("email_queue.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
