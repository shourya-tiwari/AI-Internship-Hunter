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
    GUESSED = "guessed"  # candidates exist but none is verified / publicly listed
    VERIFIED = "verified"  # independently verified OR taken verbatim from a public listing
    RISKY = "risky"
    BOUNCED = "bounced"


class ReviewStatus(StrEnum):
    OK = "ok"
    REVIEW_REQUIRED = "review_required"  # EU/UK contact held for manual review (compliance.md)
    CLEARED = "cleared"  # operator has reviewed and approved for outreach


REVIEW_STATUSES: tuple[str, ...] = tuple(s.value for s in ReviewStatus)

#: An email in one of these states is eligible for outreach generation / sending.
EMAILABLE_STATUSES: frozenset[EmailStatus] = frozenset({EmailStatus.VERIFIED})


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

EMAIL_SOURCES: tuple[str, ...] = (
    "public_page",  # published verbatim on the company's own site
    "pattern",
    "hunter",
    "apollo",
    "manual",
    "reply",
)
