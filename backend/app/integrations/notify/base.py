"""Notification-channel port (ADR-031).

Domain code depends only on :class:`NotificationProvider`; adapters wrap Telegram /
Discord / email over ``httpx`` (no SDKs, matching ADR-025). A fake in tests keeps
CI offline. Delivery errors are typed so the dispatcher can decide retry vs fail.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class NotifyError(RuntimeError):
    """Base class for notification-channel failures."""


class NotifyConfigError(NotifyError):
    """The channel is not configured (missing token / webhook)."""


class NotifyTransientError(NotifyError):
    """A retryable failure - network error, timeout, 429, or 5xx."""


class NotifyPermanentError(NotifyError):
    """The channel rejected the message and a retry will not help."""


@dataclass(slots=True)
class OutgoingNotification:
    title: str
    body: str
    #: an optional deep link back into the app (rendered as a button / footer)
    url: str | None = None


@dataclass(slots=True)
class GmailSendCtx:
    """Resolved Gmail credentials for the email channel (passed by the caller so
    ``integrations/notify`` never imports ``domains/email``)."""

    access_token: str
    from_email: str
    to_email: str


class NotificationProvider(Protocol):
    channel: str

    def is_configured(self) -> bool: ...

    async def send(self, message: OutgoingNotification) -> None: ...


def build_provider(channel: str, *, gmail_ctx: GmailSendCtx | None = None) -> NotificationProvider:
    from app.integrations.notify.discord import DiscordProvider
    from app.integrations.notify.email_channel import EmailProvider
    from app.integrations.notify.telegram import TelegramProvider

    match channel:
        case "telegram":
            return TelegramProvider()
        case "discord":
            return DiscordProvider()
        case "email":
            return EmailProvider(gmail_ctx)
    raise NotifyConfigError(f"unknown notification channel {channel!r}")
