"""Request/response schemas for the contacts domain."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.domains.contacts.enums import SENIORITIES, EmailStatus, ReviewStatus, RoleCategory

_Name = Annotated[str, Field(min_length=1, max_length=200)]


def _check_seniority(value: str | None) -> str | None:
    if value is not None and value not in SENIORITIES:
        raise ValueError(f"seniority must be one of {', '.join(SENIORITIES)}")
    return value


class ContactCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID
    full_name: _Name
    role_title: str | None = None
    role_category: RoleCategory | None = Field(
        None, description="Defaults to a value classified from role_title"
    )
    seniority: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    email: EmailStr | None = None
    email_status: EmailStatus = EmailStatus.UNKNOWN
    notes: str | None = None

    @field_validator("seniority")
    @classmethod
    def _seniority(cls, v: str | None) -> str | None:
        return _check_seniority(v)


class ContactUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: _Name | None = None
    role_title: str | None = None
    role_category: RoleCategory | None = None
    seniority: str | None = None
    is_decision_maker: bool | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    email: EmailStr | None = None
    email_status: EmailStatus | None = None
    review_status: ReviewStatus | None = None
    notes: str | None = None

    @field_validator("seniority")
    @classmethod
    def _seniority(cls, v: str | None) -> str | None:
        return _check_seniority(v)


class ContactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    full_name: str
    first_name: str | None
    last_name: str | None
    role_title: str | None
    role_category: RoleCategory
    seniority: str
    is_decision_maker: bool
    linkedin_url: str | None
    github_url: str | None
    email: str | None
    email_source: str | None
    email_status: EmailStatus
    email_confidence: float | None
    email_verified_at: datetime | None = None
    email_verification_method: str | None = None
    email_candidates: list[dict[str, Any]] = Field(default_factory=list)
    provenance: list[dict[str, Any]] = Field(default_factory=list)
    discovery_source: str | None = None
    review_status: str = "ok"
    discovery_score: float | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
