"""Contact-discovery domain helpers: scoring + the email-promotion rule.

Pure, deterministic, and unit-testable. The pipeline
(:mod:`app.pipelines.contact_discovery`) gathers candidates and verifies emails;
this module decides how good a contact is and *which* email (if any) may become the
contact's usable address - the compliance rule from ``docs/compliance.md`` /
ADR-012 lives in :func:`choose_email`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.domains.contacts.enums import DECISION_MAKER_ROLES, RoleCategory

# --------------------------------------------------------------------------- #
# ingest DTOs                                                                 #
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class ContactIngest:
    company_id: Any
    full_name: str
    role_title: str | None = None
    role_category: RoleCategory | None = None
    seniority: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    discovery_source: str | None = None
    #: ``[{source_key, url, note, seen_at}]``
    provenance: list[dict[str, Any]] = field(default_factory=list)
    #: verified ``EmailCandidate`` dicts (see ``choose_email``)
    email_candidates: list[dict[str, Any]] = field(default_factory=list)
    review_required: bool = False
    research_signal: float = 0.0


@dataclass(slots=True)
class ContactIngestResult:
    contact_id: Any
    created: bool
    email_promoted: bool
    review_required: bool


# --------------------------------------------------------------------------- #
# scoring                                                                     #
# --------------------------------------------------------------------------- #

_ROLE_WEIGHT: dict[RoleCategory, float] = {
    RoleCategory.FOUNDER: 1.0,
    RoleCategory.CO_FOUNDER: 1.0,
    RoleCategory.CTO: 1.0,
    RoleCategory.VP_ENGINEERING: 0.9,
    RoleCategory.HEAD_ENGINEERING: 0.9,
    RoleCategory.AI_LEAD: 0.85,
    RoleCategory.ML_LEAD: 0.85,
    RoleCategory.ENGINEERING_MANAGER: 0.8,
    RoleCategory.HIRING_MANAGER: 0.7,
    RoleCategory.RECRUITER: 0.45,
    RoleCategory.OTHER: 0.15,
}
_SENIORITY_WEIGHT: dict[str, float] = {
    "c_level": 1.0,
    "vp": 0.9,
    "director": 0.8,
    "lead": 0.7,
    "manager": 0.65,
    "senior": 0.5,
    "mid": 0.35,
    "unknown": 0.4,
}


def score_contact(
    *,
    role_category: RoleCategory,
    seniority: str,
    source_confidence: float,
    has_email: bool,
    research_signal: float = 0.0,
) -> float:
    """0-100 priority. Decision-maker role dominates; a resolvable email and the
    company's research score nudge it up."""
    role = _ROLE_WEIGHT.get(role_category, 0.15)
    seniority_w = _SENIORITY_WEIGHT.get(seniority, 0.4)
    base = 0.55 * role + 0.2 * seniority_w + 0.15 * max(0.0, min(1.0, source_confidence))
    base += 0.10 * max(0.0, min(1.0, research_signal))
    if has_email:
        base += 0.08
    if role_category in DECISION_MAKER_ROLES and role_category is not RoleCategory.RECRUITER:
        base += 0.04
    return round(min(1.0, base) * 100.0, 2)


# --------------------------------------------------------------------------- #
# email promotion (compliance rule)                                           #
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class ChosenEmail:
    email: str
    source: str
    status: str  # "verified" | "guessed"
    confidence: float
    verification_method: str
    verified_at: str | None


_PROMOTABLE_METHODS = {"smtp", "public_listing"}
_PROMOTABLE_STATUSES = {"deliverable"}


def merge_candidates(
    existing: list[dict[str, Any]], incoming: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Union by email; keep the row with the stronger verification / confidence."""
    by_email: dict[str, dict[str, Any]] = {}
    for row in [*existing, *incoming]:
        email = str(row.get("email", "")).strip().lower()
        if not email:
            continue
        current = by_email.get(email)
        if current is None or _candidate_rank(row) > _candidate_rank(current):
            by_email[email] = {**row, "email": email}
    return sorted(by_email.values(), key=_candidate_rank, reverse=True)


def _candidate_rank(row: dict[str, Any]) -> tuple[int, float]:
    status = str(row.get("verification_status", "unverified"))
    method = str(row.get("verification_method", "none"))
    verified = method in _PROMOTABLE_METHODS and status in _PROMOTABLE_STATUSES
    if status == "invalid":
        tier = -1
    elif verified or method == "public_listing":
        tier = 3
    elif status in ("deliverable", "risky"):
        tier = 2
    elif method in ("mx", "provider"):
        tier = 1
    else:
        tier = 0
    try:
        confidence = float(row.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    return tier, confidence


def choose_email(
    candidates: list[dict[str, Any]],
    *,
    min_confidence: float,
    is_suppressed: Callable[[str], bool],
) -> ChosenEmail | None:
    """Return the address that may be *used*, or ``None``.

    Per ADR-012 only an independently verified address (SMTP-deliverable) or one
    taken verbatim from a public listing is promotable. A bare guess is never
    returned. Suppressed addresses are skipped entirely.
    """
    for row in sorted(candidates, key=_candidate_rank, reverse=True):
        email = str(row.get("email", "")).strip().lower()
        if not email or is_suppressed(email):
            continue
        status = str(row.get("verification_status", "unverified"))
        method = str(row.get("verification_method", "none"))
        try:
            confidence = float(row.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        if status == "invalid":
            continue
        promotable = (method == "public_listing" and status != "invalid") or (
            method == "smtp" and status == "deliverable"
        )
        if not promotable or confidence < min_confidence:
            continue
        return ChosenEmail(
            email=email,
            source=str(row.get("provider", "pattern")),
            status="verified",
            confidence=round(confidence, 3),
            verification_method=method,
            verified_at=str(row.get("verified_at") or datetime.now(UTC).isoformat()),
        )
    return None
