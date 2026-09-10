"""Gmail integration (ADR-028)."""

from __future__ import annotations

from app.integrations.gmail.base import (
    GMAIL_SCOPES,
    Attachment,
    GmailAuthError,
    GmailClient,
    GmailError,
    GmailPermanentError,
    GmailTransientError,
    OAuthTokenSet,
    OutgoingEmail,
    SentEmail,
    build_gmail_client,
)

__all__ = [
    "GMAIL_SCOPES",
    "Attachment",
    "GmailAuthError",
    "GmailClient",
    "GmailError",
    "GmailPermanentError",
    "GmailTransientError",
    "OAuthTokenSet",
    "OutgoingEmail",
    "SentEmail",
    "build_gmail_client",
]
