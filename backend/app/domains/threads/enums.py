"""Enumerations for the conversation-threading domain (DATABASE.md section 5)."""

from __future__ import annotations

from enum import StrEnum


class ThreadStatus(StrEnum):
    ACTIVE = "active"
    AWAITING_REPLY = "awaiting_reply"
    REPLIED = "replied"
    CLOSED = "closed"


class ReplyIntent(StrEnum):
    POSITIVE = "positive"
    QUESTION = "question"
    NOT_NOW = "not_now"
    REJECTION = "rejection"
    REFERRAL = "referral"
    AUTO_REPLY = "auto_reply"
    BOUNCE = "bounce"
    OTHER = "other"


#: intents that count as a genuine human reply → pause the queue, stop follow-ups
GENUINE_INTENTS: frozenset[ReplyIntent] = frozenset(
    {
        ReplyIntent.POSITIVE,
        ReplyIntent.QUESTION,
        ReplyIntent.NOT_NOW,
        ReplyIntent.REJECTION,
        ReplyIntent.REFERRAL,
        ReplyIntent.OTHER,
    }
)

#: intents that warrant a generated reply draft
DRAFT_WORTHY: frozenset[ReplyIntent] = frozenset(
    {ReplyIntent.POSITIVE, ReplyIntent.QUESTION, ReplyIntent.REFERRAL}
)

SENTIMENTS: tuple[str, ...] = (
    "positive",
    "interested",
    "neutral",
    "not_now",
    "rejection",
    "auto_reply",
    "unknown",
)

CLOSED_REASONS: tuple[str, ...] = ("replied", "max_followups", "manual", "bounced")
