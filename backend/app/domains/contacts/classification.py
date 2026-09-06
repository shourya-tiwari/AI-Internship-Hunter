"""Deterministic role classification from a job title.

Rules only - no AI (ROADMAP.md M1). Returns the ``role_category``, a ``seniority``
band, and whether the person is an engineering decision-maker.
"""

from __future__ import annotations

import re

from app.domains.contacts.enums import DECISION_MAKER_ROLES, RoleCategory

# (compiled pattern, role, seniority). First match wins, so order specific -> generic.
_RULES: list[tuple[re.Pattern[str], RoleCategory, str]] = [
    (re.compile(r"\bco[-\s]?founder\b"), RoleCategory.CO_FOUNDER, "c_level"),
    (re.compile(r"\bfounder\b"), RoleCategory.FOUNDER, "c_level"),
    (re.compile(r"\b(cto|chief technology officer)\b"), RoleCategory.CTO, "c_level"),
    (
        re.compile(r"\b(vp|vice president)\b.*\b(eng|engineering|technology|technical)\b"),
        RoleCategory.VP_ENGINEERING,
        "vp",
    ),
    (
        re.compile(r"\b(vp|vice president)\b.*\b(ai|ml|machine learning|data science)\b"),
        RoleCategory.VP_ENGINEERING,
        "vp",
    ),
    (
        re.compile(r"\b(head|director)\b.*\b(engineering|platform|infrastructure)\b"),
        RoleCategory.HEAD_ENGINEERING,
        "director",
    ),
    (
        re.compile(r"\bhead\b.*\b(machine learning|ml)\b"),
        RoleCategory.ML_LEAD,
        "director",
    ),
    (re.compile(r"\bhead\b.*\bai\b"), RoleCategory.AI_LEAD, "director"),
    (
        re.compile(r"\b(engineering manager|eng manager|manager,? engineering)\b"),
        RoleCategory.ENGINEERING_MANAGER,
        "manager",
    ),
    (
        re.compile(r"\b(machine learning|ml)\b.*\blead\b|\blead\b.*\b(machine learning|ml)\b"),
        RoleCategory.ML_LEAD,
        "lead",
    ),
    (re.compile(r"\bai\b.*\blead\b|\blead\b.*\bai\b"), RoleCategory.AI_LEAD, "lead"),
    (
        re.compile(
            r"\b(technical recruiter|tech recruiter|recruiter|talent acquisition|sourcer)\b"
        ),
        RoleCategory.RECRUITER,
        "mid",
    ),
    (re.compile(r"\bhiring manager\b"), RoleCategory.HIRING_MANAGER, "manager"),
    (
        re.compile(r"\bhead\b.*\b(talent|people|hr|human resources)\b"),
        RoleCategory.RECRUITER,
        "director",
    ),
]

_SENIORITY_HINTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(chief|c[toe]o|founder)\b"), "c_level"),
    (re.compile(r"\b(vp|vice president)\b"), "vp"),
    (re.compile(r"\b(director|head of)\b"), "director"),
    (re.compile(r"\b(principal|staff|lead)\b"), "lead"),
    (re.compile(r"\bmanager\b"), "manager"),
    (re.compile(r"\b(senior|sr\.?|snr)\b"), "senior"),
    (re.compile(r"\b(junior|jr\.?|associate|intern|graduate|entry)\b"), "mid"),
]


class RoleClassification:
    __slots__ = ("is_decision_maker", "role_category", "seniority")

    def __init__(
        self, role_category: RoleCategory, seniority: str, is_decision_maker: bool
    ) -> None:
        self.role_category = role_category
        self.seniority = seniority
        self.is_decision_maker = is_decision_maker


def classify_role(title: str | None) -> RoleClassification:
    if not title or not title.strip():
        return RoleClassification(RoleCategory.OTHER, "unknown", False)

    text = title.lower()
    for pattern, role, seniority in _RULES:
        if pattern.search(text):
            return RoleClassification(role, seniority, role in DECISION_MAKER_ROLES)

    seniority = "unknown"
    for pattern, band in _SENIORITY_HINTS:
        if pattern.search(text):
            seniority = band
            break
    return RoleClassification(RoleCategory.OTHER, seniority, False)
