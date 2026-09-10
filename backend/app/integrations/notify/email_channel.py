"""Email notification channel - sends a plain-text mail via the connected Gmail
account (ADR-031). The caller resolves the token + addresses (``GmailSendCtx``) so
this module never imports ``domains``.
"""

from __future__ import annotations

from app.integrations.gmail.base import GmailError, OutgoingEmail, build_gmail_client
from app.integrations.notify.base import (
    GmailSendCtx,
    NotifyConfigError,
    NotifyTransientError,
    OutgoingNotification,
)


class EmailProvider:
    channel = "email"

    def __init__(self, ctx: GmailSendCtx | None) -> None:
        self._ctx = ctx

    def is_configured(self) -> bool:
        return self._ctx is not None and bool(self._ctx.to_email)

    async def send(self, message: OutgoingNotification) -> None:
        if self._ctx is None or not self._ctx.to_email:
            raise NotifyConfigError(
                "email channel needs a connected Gmail account + NOTIFY_EMAIL_TO"
            )
        body = message.body + (f"\n\n{message.url}" if message.url else "")
        email = OutgoingEmail(
            to_email=self._ctx.to_email,
            subject=f"[AIH] {message.title}",
            body_text=body,
            from_email=self._ctx.from_email,
            from_name="AI Internship Hunter",
        )
        try:
            await build_gmail_client().send(self._ctx.access_token, email)
        except GmailError as exc:
            raise NotifyTransientError(f"gmail notify send failed: {exc}") from exc
