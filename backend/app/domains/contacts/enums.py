"""Enumerations for the contacts domain (DATABASE.md section 2)."""

from __future__ import annotations

from enum import StrEnum


class RoleCategory(StrEnum):
    FOUNDER = "founder"
    CO_FOUNDER = "co_founder"
    CTO = "cto"
    VP_ENGINEERING = "vp_engineering"
    HEAD_ENGINEERING = "head_engineering"
    ENGINEERING_MANAGER = "engineering_manager"
    AI_LEAD = "ai_lead"
    ML_LEAD = "ml_lead"
    HIRING_MANAGER = "hiring_manager"
    RECRUITER = "recruiter"
    OTHER = "other"


class EmailStatus(StrEnum):
    UNKNOWN = "unknown"
    GUESSED = "guessed"
    VERIFIED = "verified"
    RISKY = "risky"
    BOUNCED = "bounced"


# Roles that make someone worth prioritising for outreach.
DECISION_MAKER_ROLES: frozenset[RoleCategory] = frozenset(
    {
        RoleCategory.FOUNDER,
        RoleCategory.CO_FOUNDER,
        RoleCategory.CTO,
        RoleCategory.VP_ENGINEERING,
        RoleCategory.HEAD_ENGINEERING,
        RoleCategory.ENGINEERING_MANAGER,
        RoleCategory.AI_LEAD,
        RoleCategory.ML_LEAD,
        RoleCategory.HIRING_MANAGER,
    }
)

SENIORITIES: tuple[str, ...] = (
    "c_level",
    "vp",
    "director",
    "lead",
    "manager",
    "senior",
    "mid",
    "unknown",
)

EMAIL_SOURCES: tuple[str, ...] = ("pattern", "hunter", "apollo", "manual", "reply")
