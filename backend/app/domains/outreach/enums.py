"""Enumerations for the outreach domain (DATABASE.md section 4)."""

from __future__ import annotations

from enum import StrEnum


class OutreachType(StrEnum):
    COLD_EMAIL = "cold_email"
    LINKEDIN_REQUEST = "linkedin_request"
    FOLLOW_UP_1 = "follow_up_1"
    FOLLOW_UP_2 = "follow_up_2"
    REPLY_DRAFT = "reply_draft"


class Channel(StrEnum):
    EMAIL = "email"
    LINKEDIN = "linkedin"


class MessageStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
    SENT = "sent"  # set by the email subsystem (M6), never by M5


#: types the outreach-gen pipeline produces for a fresh contact.
GENERATED_TYPES: tuple[OutreachType, ...] = (
    OutreachType.COLD_EMAIL,
    OutreachType.LINKEDIN_REQUEST,
    OutreachType.FOLLOW_UP_1,
    OutreachType.FOLLOW_UP_2,
)

ACTIVE_STATUSES: frozenset[MessageStatus] = frozenset({MessageStatus.DRAFT, MessageStatus.APPROVED})

CHANNEL_FOR_TYPE: dict[OutreachType, Channel] = {
    OutreachType.COLD_EMAIL: Channel.EMAIL,
    OutreachType.LINKEDIN_REQUEST: Channel.LINKEDIN,
    OutreachType.FOLLOW_UP_1: Channel.EMAIL,
    OutreachType.FOLLOW_UP_2: Channel.EMAIL,
    OutreachType.REPLY_DRAFT: Channel.EMAIL,
}

#: purpose (prompt + cache + ledger) per generated type.
PROMPT_PURPOSE_FOR_TYPE: dict[OutreachType, str] = {
    OutreachType.COLD_EMAIL: "outreach_cold",
    OutreachType.LINKEDIN_REQUEST: "outreach_linkedin",
    OutreachType.FOLLOW_UP_1: "outreach_followup",
    OutreachType.FOLLOW_UP_2: "outreach_followup",
    OutreachType.REPLY_DRAFT: "reply_draft",
}

RESUME_KEYS: tuple[str, ...] = ("llm", "robotics", "cv", "nlp", "backend", "ml-infra", "general")
