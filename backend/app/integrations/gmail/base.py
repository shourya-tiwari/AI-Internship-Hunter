"""Gmail port (ADR-028).

Domain code depends only on :class:`GmailClient`; the Google adapter wraps the
OAuth2 token endpoint and the Gmail REST API over ``httpx`` (no SDK, matching
ADR-025). A :class:`FakeGmailClient` in tests keeps CI offline.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr
from typing import Protocol

GMAIL_SCOPES = (
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "openid",
    "email",
)


class GmailError(RuntimeError):
    """Base class for Gmail adapter failures."""


class GmailAuthError(GmailError):
    """Token exchange / refresh failed, or the account is not connected."""


class GmailTransientError(GmailError):
    """A retryable failure - network error, timeout, 429, or 5xx."""


class GmailPermanentError(GmailError):
    """Gmail rejected the message and a retry will not help (4xx other than 429)."""


@dataclass(slots=True)
class OAuthTokenSet:
    access_token: str
    refresh_token: str | None
    scope: str
    expires_at: datetime
    email_address: str | None = None

    @classmethod
    def from_response(
        cls, data: dict[str, object], *, refresh_fallback: str | None = None
    ) -> OAuthTokenSet:
        expires_in = int(str(data.get("expires_in") or 3600))
        refresh = str(data["refresh_token"]) if data.get("refresh_token") else refresh_fallback
        return cls(
            access_token=str(data["access_token"]),
            refresh_token=refresh,
            scope=str(data.get("scope", "")),
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_in),
            email_address=str(data["email"]) if data.get("email") else None,
        )


@dataclass(slots=True)
class Attachment:
    filename: str
    content: bytes
    mime_type: str = "application/pdf"


@dataclass(slots=True)
class OutgoingEmail:
    to_email: str
    subject: str
    body_text: str
    from_email: str
    from_name: str | None = None
    attachments: list[Attachment] = field(default_factory=list)
    #: set for follow-ups so Gmail keeps them in the original thread
    thread_id: str | None = None
    in_reply_to: str | None = None
    references: str | None = None

    def to_mime_base64(self) -> str:
        if self.attachments:
            msg: MIMEText | MIMEMultipart = MIMEMultipart()
            msg.attach(MIMEText(self.body_text, "plain", "utf-8"))
            for att in self.attachments:
                part = MIMEApplication(att.content, _subtype=att.mime_type.split("/")[-1])
                part.add_header("Content-Disposition", "attachment", filename=att.filename)
                msg.attach(part)
        else:
            msg = MIMEText(self.body_text, "plain", "utf-8")
        msg["To"] = self.to_email
        msg["From"] = formataddr((self.from_name or "", self.from_email))
        msg["Subject"] = self.subject
        if self.in_reply_to:
            msg["In-Reply-To"] = self.in_reply_to
            msg["References"] = self.references or self.in_reply_to
        return base64.urlsafe_b64encode(msg.as_bytes()).decode()


@dataclass(slots=True)
class SentEmail:
    gmail_message_id: str
    gmail_thread_id: str


@dataclass(slots=True)
class InboundMessage:
    """A parsed inbound Gmail message (M8)."""

    gmail_message_id: str
    gmail_thread_id: str
    from_email: str
    from_name: str
    subject: str
    snippet: str
    body_text: str
    received_at: datetime
    headers: dict[str, str] = field(default_factory=dict)
    label_ids: list[str] = field(default_factory=list)


@dataclass(slots=True)
class HistoryPage:
    message_ids: list[str]
    new_history_id: str | None


class GmailClient(Protocol):
    def authorization_url(self, state: str) -> str: ...

    async def exchange_code(self, code: str) -> OAuthTokenSet: ...

    async def refresh(self, refresh_token: str) -> OAuthTokenSet: ...

    async def send(self, access_token: str, email: OutgoingEmail) -> SentEmail: ...

    async def get_profile(self, access_token: str) -> dict[str, str]: ...

    async def list_history(self, access_token: str, start_history_id: str) -> HistoryPage: ...

    async def list_message_ids(
        self, access_token: str, query: str, *, max_results: int = 50
    ) -> list[str]: ...

    async def get_message(self, access_token: str, message_id: str) -> InboundMessage: ...


def build_gmail_client() -> GmailClient:
    from app.integrations.gmail.google import GoogleGmailClient

    return GoogleGmailClient()
