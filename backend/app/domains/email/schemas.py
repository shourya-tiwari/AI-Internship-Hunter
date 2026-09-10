"""Request/response schemas for the email-delivery domain (API_SPEC.md section 4.6)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.domains.email.enums import QueueStatus, SendMode


class EmailQueueRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    outreach_message_id: uuid.UUID
    company_id: uuid.UUID
    contact_id: uuid.UUID | None
    to_email: str
    mode: SendMode
    status: QueueStatus
    priority: int
    scheduled_for: datetime | None
    cooldown_reason: str | None
    force_send: bool
    attempts: int
    max_attempts: int
    gmail_thread_id: str | None
    gmail_message_id: str | None
    sent_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class EmailEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: str
    payload: dict[str, Any]
    occurred_at: datetime


class MessageSnapshot(BaseModel):
    id: uuid.UUID
    type: str
    subject: str | None
    body: str
    resume_key: str | None
    personalization_score: int | None


class EmailQueueDetail(EmailQueueRead):
    events: list[EmailEventRead] = Field(default_factory=list)
    message: MessageSnapshot | None = None


class RescheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheduled_for: datetime | None = None
    priority: int | None = Field(default=None, ge=0, le=1000)


class BulkEnqueueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_ids: list[uuid.UUID] | None = None
    dry_run: bool = False


class ReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ordered_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class CancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = None


class QueueStatusSummary(BaseModel):
    global_paused: bool
    sent_today: int
    daily_cap: int
    effective_daily_cap: int
    sent_this_hour: int
    hourly_cap: int
    window: dict[str, Any]
    within_window: bool
    next_send_at: datetime | None
    gmail_connected: bool
    counts_by_status: dict[str, int]


class GmailConnectionRead(BaseModel):
    connected: bool
    email_address: str | None = None
    scope: str | None = None
    expires_at: datetime | None = None
    sending_domain_ok: bool = True


class GmailAuthUrlRead(BaseModel):
    authorization_url: str
    state: str
