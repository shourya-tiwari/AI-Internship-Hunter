"""Offline fake for :class:`GmailClient` - deterministic, records what it sent."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.integrations.gmail.base import (
    GmailPermanentError,
    GmailTransientError,
    HistoryPage,
    InboundMessage,
    OAuthTokenSet,
    OutgoingEmail,
    SentEmail,
)


class FakeGmailClient:
    """``fail_next`` raises on the next ``send``; ``permanent`` picks the error class.

    ``inbox`` maps a message id -> :class:`InboundMessage` for the reply-scan tests;
    ``history`` is the ordered list of ids ``list_history`` returns.
    """

    def __init__(self, *, email_address: str = "hire@sending.example") -> None:
        self.email_address = email_address
        self.sent: list[OutgoingEmail] = []
        self.fail_next = 0
        self.permanent = False
        self.permanent_error = "fake gmail failure"
        self.refresh_calls = 0
        self.exchange_calls = 0
        self.inbox: dict[str, InboundMessage] = {}
        self.history: list[str] = []
        self.profile_history_id = "1000"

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
            if self.permanent:
                raise GmailPermanentError(self.permanent_error)
            raise GmailTransientError("fake transient failure")
        self.sent.append(email)
        return SentEmail(
            gmail_message_id=f"msg-{uuid.uuid4().hex[:12]}",
            gmail_thread_id=email.thread_id or f"thr-{uuid.uuid4().hex[:12]}",
        )

    async def get_profile(self, access_token: str) -> dict[str, str]:
        return {"emailAddress": self.email_address, "historyId": self.profile_history_id}

    async def list_history(self, access_token: str, start_history_id: str) -> HistoryPage:
        return HistoryPage(message_ids=list(self.history), new_history_id="2000")

    async def list_message_ids(
        self, access_token: str, query: str, *, max_results: int = 50
    ) -> list[str]:
        return list(self.inbox)

    async def get_message(self, access_token: str, message_id: str) -> InboundMessage:
        if message_id not in self.inbox:
            raise KeyError(message_id)
        return self.inbox[message_id]


def inbound(
    *,
    thread_id: str,
    from_email: str = "dana@nimbus.ai",
    subject: str = "Re: Intro",
    body: str = "Thanks, let's set up a call next week.",
    headers: dict[str, str] | None = None,
    message_id: str | None = None,
) -> InboundMessage:
    return InboundMessage(
        gmail_message_id=message_id or f"in-{uuid.uuid4().hex[:10]}",
        gmail_thread_id=thread_id,
        from_email=from_email,
        from_name="Dana Ito",
        subject=subject,
        snippet=body[:80],
        body_text=body,
        received_at=datetime.now(UTC),
        headers={"from": from_email, "subject": subject, **(headers or {})},
        label_ids=["INBOX"],
    )
