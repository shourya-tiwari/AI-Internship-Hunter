"""Deterministic company scoring (ROADMAP.md M2, ARCHITECTURE.md section 5).

Pure functions - no DB, no AI. Produces a ``discovery_score`` in 0-100 and a
``priority`` bucket from weighted signals. Weights come from
``settings["scoring.weights"]``; an operator profile refines relevance.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.core.discovery import ProfileSnapshot
from app.domains.companies.enums import CompanyPriority

# Default tech keywords used by the ``stack_match`` signal when the profile has no skills.
_DEFAULT_TECH_KEYWORDS = (
    "python",
    "pytorch",
    "tensorflow",
    "llm",
    "rag",
    "langchain",
    "transformers",
    "kubernetes",
    "rust",
    "golang",
    "typescript",
    "react",
    "postgres",
    "spark",
    "ray",
    "cuda",
)

_SIZE_SCORE = {
    "1-10": 1.0,
    "11-50": 0.85,
    "51-200": 0.55,
    "201-500": 0.35,
    "501-1000": 0.2,
    "1000+": 0.1,
}

_SIGNAL_KEYS = (
    "ai_domain_match",
    "has_internship_role",
    "hiring_recency",
    "small_team",
    "stack_match",
    "location_fit",
)

_HIGH_THRESHOLD = 75.0
_NORMAL_THRESHOLD = 50.0


@dataclass(slots=True)
class ScoringInput:
    ai_domains: list[str] = field(default_factory=list)
    has_internship: bool = False
    has_early_career: bool = False
    newest_job_posted_at: datetime | None = None
    job_count: int = 0
    size_bucket: str | None = None
    text: str = ""
    location: str | None = None
    is_remote: bool = False


@dataclass(slots=True)
class ScoringResult:
    score: float
    priority: CompanyPriority
    breakdown: dict[str, float]


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _ai_domain_match(inp: ScoringInput, profile: ProfileSnapshot) -> float:
    if not inp.ai_domains:
        return 0.0
    targets = {d.lower() for d in profile.target_ai_domains}
    if not targets:
        return 0.6  # it's an AI company, we just don't know the operator's focus
    overlap = targets & {d.lower() for d in inp.ai_domains}
    return 1.0 if overlap else 0.3


def _has_internship_role(inp: ScoringInput) -> float:
    if inp.has_internship:
        return 1.0
    if inp.has_early_career:
        return 0.6
    return 0.0


def _hiring_recency(inp: ScoringInput) -> float:
    if inp.job_count == 0 or inp.newest_job_posted_at is None:
        return 0.2 if inp.job_count else 0.0
    posted = inp.newest_job_posted_at
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=UTC)
    age_days = (datetime.now(UTC) - posted).days
    if age_days <= 30:
        return 1.0
    if age_days <= 90:
        return 0.6
    return 0.25


def _small_team(inp: ScoringInput) -> float:
    return _SIZE_SCORE.get(inp.size_bucket or "", 0.45)


def _stack_match(inp: ScoringInput, profile: ProfileSnapshot) -> float:
    if not inp.text:
        return 0.3
    keywords = [k.lower() for k in (profile.skills or _DEFAULT_TECH_KEYWORDS)]
    haystack = inp.text.lower()
    hits = sum(1 for k in keywords if re.search(rf"\b{re.escape(k)}\b", haystack))
    return _clamp01(hits / 4)


def _location_fit(inp: ScoringInput, profile: ProfileSnapshot) -> float:
    if inp.is_remote:
        return 1.0
    if not profile.target_locations:
        return 0.6
    if not inp.location:
        return 0.5
    location = inp.location.lower()
    return 1.0 if any(t.lower() in location for t in profile.target_locations) else 0.2


def score_company(
    inp: ScoringInput, profile: ProfileSnapshot, weights: dict[str, float]
) -> ScoringResult:
    signals = {
        "ai_domain_match": _ai_domain_match(inp, profile),
        "has_internship_role": _has_internship_role(inp),
        "hiring_recency": _hiring_recency(inp),
        "small_team": _small_team(inp),
        "stack_match": _stack_match(inp, profile),
        "location_fit": _location_fit(inp, profile),
    }
    weighted = {k: round(signals[k], 3) for k in _SIGNAL_KEYS}
    total_weight = sum(weights.get(k, 0.0) for k in _SIGNAL_KEYS) or 1.0
    raw = sum(weights.get(k, 0.0) * signals[k] for k in _SIGNAL_KEYS) / total_weight
    score = round(_clamp01(raw) * 100, 2)

    if score >= _HIGH_THRESHOLD:
        priority = CompanyPriority.HIGH
    elif score >= _NORMAL_THRESHOLD:
        priority = CompanyPriority.NORMAL
    else:
        priority = CompanyPriority.LOW

    return ScoringResult(score=score, priority=priority, breakdown=weighted)
