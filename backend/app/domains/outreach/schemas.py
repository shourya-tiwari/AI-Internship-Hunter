"""Pydantic models: LLM outreach + score output (lenient) + API shapes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domains.outreach.enums import Channel, MessageStatus, OutreachType

# --------------------------------------------------------------------------- #
# LLM output (lenient - one bounded repair retry, like research)              #
# --------------------------------------------------------------------------- #


class _Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class OutreachDraft(_Lenient):
    subject: str = ""
    body: str
    why_this_company: list[str] = Field(default_factory=list)
    talking_points: list[str] = Field(default_factory=list)

    @field_validator("body")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("outreach body is empty")
        return v.strip()


class ScoreCheck(_Lenient):
    label: str = ""
    passed: bool = False


class PersonalizationScore(_Lenient):
    score: int = 0
    checks: list[ScoreCheck] = Field(default_factory=list)
    notes: str = ""

    @field_validator("score", mode="before")
    @classmethod
    def _clamp(cls, v: Any) -> int:
        try:
            return max(0, min(100, round(float(v))))
        except (TypeError, ValueError):
            return 0

    def failed_labels(self) -> list[str]:
        return [c.label for c in self.checks if not c.passed and c.label]


# --------------------------------------------------------------------------- #
# API                                                                         #
# --------------------------------------------------------------------------- #


class OutreachMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    contact_id: uuid.UUID | None
    type: OutreachType
    channel: Channel
    parent_message_id: uuid.UUID | None
    status: MessageStatus
    subject: str | None
    body: str
    resume_id: uuid.UUID | None
    personalization_score: int | None
    score_breakdown: dict[str, Any]
    generations: list[dict[str, Any]]
    needs_review: bool
    model: str | None
    prompt_version: str | None
    edited_by_user: bool
    reject_reason: str | None
    created_at: datetime
    updated_at: datetime


class OutreachGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID
    contact_id: uuid.UUID
    type: OutreachType = OutreachType.COLD_EMAIL


class OutreachPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str | None = None
    body: str | None = None
    resume_id: uuid.UUID | None = None


class OutreachRegenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instructions: str | None = None


class OutreachRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = None


class ResumeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    label: str
    file_name: str
    content_type: str | None
    size_bytes: int | None
    tags: list[str]
    is_default: bool
    created_at: datetime
    updated_at: datetime
