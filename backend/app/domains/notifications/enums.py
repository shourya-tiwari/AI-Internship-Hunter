"""Enumerations for the notifications domain (DATABASE.md section 7)."""

from __future__ import annotations

from enum import StrEnum


class NotificationChannel(StrEnum):
    TELEGRAM = "telegram"
    DISCORD = "discord"
    EMAIL = "email"


class NotificationStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    RETRYING = "retrying"
    FAILED = "failed"
    SKIPPED = "skipped"  # channel not configured at delivery time


CHANNELS: tuple[str, ...] = tuple(c.value for c in NotificationChannel)

#: statuses the delivery loop will pick up
DELIVERABLE: frozenset[str] = frozenset(
    {NotificationStatus.PENDING.value, NotificationStatus.RETRYING.value}
)
