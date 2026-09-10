"""Request/response schemas for the notifications domain (API_SPEC.md section 4.13)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.domains.notifications.enums import NotificationChannel, NotificationStatus


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    channel: NotificationChannel
    title: str
    body: str
    url: str | None
    payload: dict[str, Any]
    status: NotificationStatus
    attempts: int
    max_attempts: int
    next_attempt_at: datetime | None
    last_error: str | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TestNotificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: NotificationChannel


class TestNotificationResult(BaseModel):
    channel: NotificationChannel
    delivered: bool
    error: str | None = None
