"""Unit tests for deterministic internship / early-career classification."""

from __future__ import annotations

import pytest

from app.domains.jobs.classification import classify_job


@pytest.mark.parametrize(
    ("title", "is_internship", "is_early_career"),
    [
        ("Machine Learning Intern", True, True),
        ("Summer 2027 Software Engineering Internship", True, True),
        ("AI Co-op (Fall)", True, True),
        ("New Grad Software Engineer", False, True),
        ("Junior ML Engineer", False, True),
        ("Entry-Level Data Scientist", False, True),
        ("Senior Research Scientist", False, False),
        ("Staff Software Engineer", False, False),
    ],
)
def test_classify_job(title: str, is_internship: bool, is_early_career: bool) -> None:
    result = classify_job(title)
    assert result.is_internship is is_internship
    assert result.is_early_career is is_early_career


def test_classify_job_reads_description() -> None:
    result = classify_job("Software Engineer", "This is a 12-week internship for students.")
    assert result.is_internship is True
