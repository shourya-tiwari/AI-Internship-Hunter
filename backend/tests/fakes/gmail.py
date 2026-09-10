"""Offline fake for :class:`GmailClient` - deterministic, records what it sent."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.integrations.gmail.base import (
    GmailPermanentError,
    GmailTransientError,
    OAuthTokenSet,
    OutgoingEmail,
    SentEmail,
)


class FakeGmailClient:
    """``fail_next`` raises on the next ``send``; ``permanent`` picks the error class."""

    def __init__(self, *, email_address: str = "hire@sending.example") -> None:
        self.email_address = email_address
        self.sent: list[OutgoingEmail] = []
        self.fail_next = 0
        self.permanent = False
        self.refresh_calls = 0
        self.exchange_calls = 0

    def authorization_url(self, state: str) -> str:
        return f"https://accounts.google.example/o/oauth2/v2/auth?state={state}"

    async def exchange_code(self, code: str) -> OAuthTokenSet:
        self.exchange_calls += 1
        return OAuthTokenSet(
            access_token=f"access-{code}",
            refresh_token="refresh-token",
            scope="https://www.googleapis.com/auth/gmail.send",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            email_address=self.email_address,
        )

    async def refresh(self, refresh_token: str) -> OAuthTokenSet:
        self.refresh_calls += 1
        return OAuthTokenSet(
            access_token=f"access-refreshed-{self.refresh_calls}",
            refresh_token=refresh_token,
            scope="https://www.googleapis.com/auth/gmail.send",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            email_address=self.email_address,
        )

    async def send(self, access_token: str, email: OutgoingEmail) -> SentEmail:
        if self.fail_next > 0:
            self.fail_next -= 1
            exc = GmailPermanentError if self.permanent else GmailTransientError
            raise exc("fake gmail failure")
        self.sent.append(email)
        return SentEmail(
            gmail_message_id=f"msg-{uuid.uuid4().hex[:12]}",
            gmail_thread_id=email.thread_id or f"thr-{uuid.uuid4().hex[:12]}",
        )
