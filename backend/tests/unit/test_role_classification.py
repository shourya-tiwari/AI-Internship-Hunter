"""Unit tests for deterministic contact role classification."""

from __future__ import annotations

import pytest

from app.domains.contacts.classification import classify_role
from app.domains.contacts.enums import RoleCategory


@pytest.mark.parametrize(
    ("title", "role", "decision_maker"),
    [
        ("Co-Founder & CTO", RoleCategory.CO_FOUNDER, True),
        ("Founder", RoleCategory.FOUNDER, True),
        ("Chief Technology Officer", RoleCategory.CTO, True),
        ("VP of Engineering", RoleCategory.VP_ENGINEERING, True),
        ("Vice President, Machine Learning", RoleCategory.VP_ENGINEERING, True),
        ("Head of Engineering", RoleCategory.HEAD_ENGINEERING, True),
        ("Director of Platform", RoleCategory.HEAD_ENGINEERING, True),
        ("Head of AI", RoleCategory.AI_LEAD, True),
        ("Head of Machine Learning", RoleCategory.ML_LEAD, True),
        ("Engineering Manager", RoleCategory.ENGINEERING_MANAGER, True),
        ("ML Lead", RoleCategory.ML_LEAD, True),
        ("AI Tech Lead", RoleCategory.AI_LEAD, True),
        ("Technical Recruiter", RoleCategory.RECRUITER, False),
        ("Talent Acquisition Partner", RoleCategory.RECRUITER, False),
        ("Hiring Manager", RoleCategory.HIRING_MANAGER, True),
        ("Senior Software Engineer", RoleCategory.OTHER, False),
        ("Product Designer", RoleCategory.OTHER, False),
        ("", RoleCategory.OTHER, False),
        (None, RoleCategory.OTHER, False),
    ],
)
def test_classify_role(title: str | None, role: RoleCategory, decision_maker: bool) -> None:
    result = classify_role(title)
    assert result.role_category == role
    assert result.is_decision_maker == decision_maker


@pytest.mark.parametrize(
    ("title", "seniority"),
    [
        ("Senior Software Engineer", "senior"),
        ("Staff Engineer", "lead"),
        ("Junior Developer", "mid"),
        ("Software Engineer", "unknown"),
    ],
)
def test_seniority_hint_for_uncategorised_titles(title: str, seniority: str) -> None:
    assert classify_role(title).seniority == seniority
