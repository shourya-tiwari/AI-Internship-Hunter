"""Enumerations and controlled vocabularies for the companies domain.

Native PostgreSQL enums back the stable sets (`priority`, `status`). Sets expected to
churn (`funding_stage`, `size_bucket`, `hiring_status`) are stored as text with a CHECK
constraint - see DATABASE.md section 9.
"""

from __future__ import annotations

from enum import StrEnum


class CompanyPriority(StrEnum):
    DREAM = "dream"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class CompanyStatus(StrEnum):
    DISCOVERED = "discovered"
    RESEARCHING = "researching"
    RESEARCHED = "researched"
    CONTACT_PENDING = "contact_pending"
    READY = "ready"
    IN_OUTREACH = "in_outreach"
    ENGAGED = "engaged"
    PAUSED = "paused"
    CLOSED = "closed"


SIZE_BUCKETS: tuple[str, ...] = (
    "1-10",
    "11-50",
    "51-200",
    "201-500",
    "501-1000",
    "1000+",
)

FUNDING_STAGES: tuple[str, ...] = (
    "pre-seed",
    "seed",
    "series-a",
    "series-b",
    "series-c+",
    "public",
    "bootstrapped",
    "unknown",
)

HIRING_STATUSES: tuple[str, ...] = (
    "actively-hiring",
    "some-roles",
    "no-roles",
    "unknown",
)

# Controlled vocabulary for `companies.ai_domains` (free to extend).
AI_DOMAINS: tuple[str, ...] = (
    "llm",
    "rag",
    "nlp",
    "cv",
    "speech",
    "robotics",
    "ml-infra",
    "ml-platform",
    "agents",
    "search",
    "recommendation",
    "generative-media",
    "autonomous-driving",
    "bioml",
    "other",
)
