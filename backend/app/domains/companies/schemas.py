"""Request/response schemas for the companies domain."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from app.domains.companies.enums import (
    AI_DOMAINS,
    FUNDING_STAGES,
    HIRING_STATUSES,
    SIZE_BUCKETS,
    CompanyPriority,
    CompanyStatus,
)

_Name = Annotated[str, Field(min_length=1, max_length=200)]


def _validate_ai_domains(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    unknown = sorted(set(value) - set(AI_DOMAINS))
    if unknown:
        raise ValueError(f"unknown ai_domains: {', '.join(unknown)}")
    return sorted(set(value))


def _validate_choice(value: str | None, allowed: tuple[str, ...], field: str) -> str | None:
    if value is not None and value not in allowed:
        raise ValueError(f"{field} must be one of {', '.join(allowed)}")
    return value


class CompanyCounts(BaseModel):
    jobs: int
    internships: int
    contacts: int
    contacts_with_email: int


class CompanyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: _Name
    website: HttpUrl | None = None
    careers_url: HttpUrl | None = None
    linkedin_url: str | None = None
    domain: str | None = Field(None, description="Overrides the domain derived from website")
    location: str | None = None
    hq_country: str | None = Field(None, min_length=2, max_length=2)
    size_bucket: str | None = None
    funding_stage: str = "unknown"
    ai_domains: list[str] = Field(default_factory=list)
    hiring_status: str = "unknown"
    has_internships: bool | None = None
    priority: CompanyPriority = CompanyPriority.NORMAL
    status: CompanyStatus = CompanyStatus.DISCOVERED
    notes: str | None = None
    source_key: str = Field("manual", max_length=60)

    @field_validator("hq_country")
    @classmethod
    def _country(cls, v: str | None) -> str | None:
        return v.upper() if v else v

    @field_validator("ai_domains")
    @classmethod
    def _ai_domains(cls, v: list[str]) -> list[str]:
        return _validate_ai_domains(v) or []

    @field_validator("size_bucket")
    @classmethod
    def _size(cls, v: str | None) -> str | None:
        return _validate_choice(v, SIZE_BUCKETS, "size_bucket")

    @field_validator("funding_stage")
    @classmethod
    def _funding(cls, v: str) -> str:
        return _validate_choice(v, FUNDING_STAGES, "funding_stage") or "unknown"

    @field_validator("hiring_status")
    @classmethod
    def _hiring(cls, v: str) -> str:
        return _validate_choice(v, HIRING_STATUSES, "hiring_status") or "unknown"


class CompanyUpdate(BaseModel):
    """PATCH - every field optional; only provided fields change."""

    model_config = ConfigDict(extra="forbid")

    name: _Name | None = None
    website: HttpUrl | None = None
    careers_url: HttpUrl | None = None
    linkedin_url: str | None = None
    domain: str | None = None
    location: str | None = None
    hq_country: str | None = Field(None, min_length=2, max_length=2)
    size_bucket: str | None = None
    funding_stage: str | None = None
    ai_domains: list[str] | None = None
    hiring_status: str | None = None
    has_internships: bool | None = None
    priority: CompanyPriority | None = None
    status: CompanyStatus | None = None
    cooldown_until: datetime | None = None
    queue_paused: bool | None = None
    notes: str | None = None

    @field_validator("hq_country")
    @classmethod
    def _country(cls, v: str | None) -> str | None:
        return v.upper() if v else v

    @field_validator("ai_domains")
    @classmethod
    def _ai_domains(cls, v: list[str] | None) -> list[str] | None:
        return _validate_ai_domains(v)

    @field_validator("size_bucket")
    @classmethod
    def _size(cls, v: str | None) -> str | None:
        return _validate_choice(v, SIZE_BUCKETS, "size_bucket")

    @field_validator("funding_stage")
    @classmethod
    def _funding(cls, v: str | None) -> str | None:
        return _validate_choice(v, FUNDING_STAGES, "funding_stage")

    @field_validator("hiring_status")
    @classmethod
    def _hiring(cls, v: str | None) -> str | None:
        return _validate_choice(v, HIRING_STATUSES, "hiring_status")


class CompanyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    domain: str | None
    website: str | None
    careers_url: str | None
    linkedin_url: str | None
    location: str | None
    hq_country: str | None
    size_bucket: str | None
    funding_stage: str
    ai_domains: list[str]
    hiring_status: str
    has_internships: bool | None
    discovery_score: float | None
    priority: CompanyPriority
    status: CompanyStatus
    cooldown_until: datetime | None
    queue_paused: bool
    first_source_key: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
    counts: CompanyCounts | None = None
