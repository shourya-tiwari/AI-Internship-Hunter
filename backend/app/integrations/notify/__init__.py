"""Notification channels (ADR-031)."""

from __future__ import annotations

from app.integrations.notify.base import (
    GmailSendCtx,
    NotificationProvider,
    NotifyConfigError,
    NotifyError,
    NotifyPermanentError,
    NotifyTransientError,
    OutgoingNotification,
    build_provider,
)

__all__ = [
    "GmailSendCtx",
    "NotificationProvider",
    "NotifyConfigError",
    "NotifyError",
    "NotifyPermanentError",
    "NotifyTransientError",
    "OutgoingNotification",
    "build_provider",
]
