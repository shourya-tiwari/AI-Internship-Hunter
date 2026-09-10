"""Request/response schemas for the threads domain (API_SPEC.md section 4.7)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domains.threads.enums import ThreadStatus


class ThreadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    contact_id: uuid.UUID | None
    gmail_thread_id: str
    subject: str | None
    status: ThreadStatus
    sentiment: str
    followups_sent: int
    max_followups: int
    next_followup_at: datetime | None
    last_inbound_at: datetime | None
    last_outbound_at: datetime | None
    closed_reason: str | None
    created_at: datetime
    updated_at: datetime


class InboundMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    gmail_message_id: str
    from_email: str | None
    subject: str | None
    snippet: str | None
    body: str | None
    received_at: datetime
    is_auto_reply: bool
    intent: str | None


class TimelineEntry(BaseModel):
    kind: Literal["outbound", "inbound"]
    at: datetime
    type: str
    status: str | None = None
    subject: str | None = None
    body: str | None = None
    intent: str | None = None
    is_auto_reply: bool | None = None


class ThreadDetail(ThreadRead):
    timeline: list[TimelineEntry] = Field(default_factory=list)
    reply_draft_id: uuid.UUID | None = None


class ThreadPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ThreadStatus | None = None
    sentiment: str | None = None
    max_followups: int | None = Field(default=None, ge=0, le=10)
    next_followup_at: datetime | None = None


class ThreadActionResult(BaseModel):
    thread: ThreadRead
    affected: int = 0
    detail: dict[str, Any] = Field(default_factory=dict)
