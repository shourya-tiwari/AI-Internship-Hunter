"""Request/response schemas for the jobs domain."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from app.domains.jobs.models import EMPLOYMENT_TYPES, JOB_STATUSES

_Title = Annotated[str, Field(min_length=1, max_length=300)]


def _check_choice(value: str | None, allowed: tuple[str, ...], field: str) -> str | None:
    if value is not None and value not in allowed:
        raise ValueError(f"{field} must be one of {', '.join(allowed)}")
    return value


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID
    title: _Title
    url: HttpUrl
    location: str | None = None
    is_remote: bool | None = None
    employment_type: str | None = None
    is_internship: bool | None = Field(None, description="Defaults to a classified value")
    is_early_career: bool | None = None
    description: str | None = None
    posted_at: datetime | None = None
    status: str = "open"
    ats_provider: str | None = None
    ats_job_id: str | None = None

    @field_validator("employment_type")
    @classmethod
    def _employment(cls, v: str | None) -> str | None:
        return _check_choice(v, EMPLOYMENT_TYPES, "employment_type")

    @field_validator("status")
    @classmethod
    def _status(cls, v: str) -> str:
        return _check_choice(v, JOB_STATUSES, "status") or "open"


class JobUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: _Title | None = None
    url: HttpUrl | None = None
    location: str | None = None
    is_remote: bool | None = None
    employment_type: str | None = None
    is_internship: bool | None = None
    is_early_career: bool | None = None
    description: str | None = None
    posted_at: datetime | None = None
    status: str | None = None

    @field_validator("employment_type")
    @classmethod
    def _employment(cls, v: str | None) -> str | None:
        return _check_choice(v, EMPLOYMENT_TYPES, "employment_type")

    @field_validator("status")
    @classmethod
    def _status(cls, v: str | None) -> str | None:
        return _check_choice(v, JOB_STATUSES, "status")


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    title: str
    url: str
    ats_provider: str | None
    ats_job_id: str | None
    location: str | None
    is_remote: bool | None
    employment_type: str | None
    is_internship: bool
    is_early_career: bool
    description: str | None
    posted_at: datetime | None
    discovered_at: datetime
    status: str
    created_at: datetime
    updated_at: datetime
