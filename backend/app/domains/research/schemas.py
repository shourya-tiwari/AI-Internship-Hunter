"""Pydantic models: LLM research output (validated) + API read shapes.

The LLM-output models are deliberately lenient - unknown keys are ignored and
missing lists default to empty - so a slightly-off completion still validates
after at most one repair retry (ADR-010). What must be present is the section
*structure*; a wholly missing section fails validation.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

# --------------------------------------------------------------------------- #
# LLM output                                                                  #
# --------------------------------------------------------------------------- #


class _Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class Overview(_Lenient):
    what_they_build: str = ""
    industry: str = ""
    products: list[str] = Field(default_factory=list)


class Technical(_Lenient):
    ai_focus: str = ""
    technologies: list[str] = Field(default_factory=list)
    products: list[str] = Field(default_factory=list)
    stack: list[str] = Field(default_factory=list)


class HiringIntel(_Lenient):
    internship_openings: list[str] = Field(default_factory=list)
    recent_hiring: str = ""
    growth: str = ""


class BusinessIntel(_Lenient):
    funding: str = ""
    investors: list[str] = Field(default_factory=list)
    recent_news: list[str] = Field(default_factory=list)
    growth: str = ""


class CandidateFit(_Lenient):
    summary: str = ""
    match_points: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


class WhyThisCompany(_Lenient):
    bullets: list[str] = Field(default_factory=list)


class Source(_Lenient):
    url: str = ""
    title: str = ""
    used_for: str = ""


def _clamp_confidence(value: Any) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, num))


class ResearchOutput(_Lenient):
    overview: Overview
    technical: Technical
    hiring_intel: HiringIntel
    business_intel: BusinessIntel
    candidate_fit: CandidateFit
    why_this_company: WhyThisCompany
    sources: list[Source] = Field(default_factory=list)
    confidence: float = 0.0

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v: Any) -> float:
        return _clamp_confidence(v)


class WhyCompanyOutput(_Lenient):
    bullets: list[str] = Field(default_factory=list)
    confidence: float = 0.0

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v: Any) -> float:
        return _clamp_confidence(v)

    @field_validator("bullets")
    @classmethod
    def _non_empty(cls, v: list[str]) -> list[str]:
        cleaned = [b.strip() for b in v if b and b.strip()]
        if not cleaned:
            raise ValueError("why_this_company needs at least one bullet")
        return cleaned


# --------------------------------------------------------------------------- #
# API read models                                                             #
# --------------------------------------------------------------------------- #


class CompanyResearchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    model: str
    prompt_version: str
    overview: dict[str, Any]
    technical: dict[str, Any]
    hiring_intel: dict[str, Any]
    business_intel: dict[str, Any]
    candidate_fit: dict[str, Any]
    why_this_company: dict[str, Any]
    sources: list[dict[str, Any]]
    tokens_used: int | None
    cost_usd: float | None
    confidence: float | None
    generated_at: datetime


class CompanyResearchVersionRead(CompanyResearchRead):
    superseded_at: datetime
