"""Request/response schemas for the profile domain."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Skill(BaseModel):
    name: str
    level: str | None = None


class Project(BaseModel):
    name: str
    blurb: str | None = None
    url: HttpUrl | None = None
    domains: list[str] = Field(default_factory=list)


class ProfileBase(BaseModel):
    full_name: str | None = None
    headline: str | None = None
    summary: str | None = None
    portfolio_url: HttpUrl | None = None
    github_url: HttpUrl | None = None
    linkedin_url: HttpUrl | None = None
    skills: list[Skill] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)
    target_locations: list[str] = Field(default_factory=list)
    exclusions: dict[str, list[str]] = Field(default_factory=dict)
    from_email: str | None = None
    sending_timezone: str = "Asia/Kolkata"


class ProfileUpdate(ProfileBase):
    """Full replacement of the profile (PUT semantics)."""


class ProfileResponse(ProfileBase):
    model_config = ConfigDict(from_attributes=True)

    updated_at: datetime
    profile_complete: bool
