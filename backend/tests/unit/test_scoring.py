"""Unit tests for the deterministic company scorer."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.discovery import ProfileSnapshot
from app.domains.companies.enums import CompanyPriority
from app.domains.companies.scoring import ScoringInput, score_company

_WEIGHTS = {
    "ai_domain_match": 0.30,
    "has_internship_role": 0.25,
    "hiring_recency": 0.15,
    "small_team": 0.10,
    "stack_match": 0.10,
    "location_fit": 0.10,
}


def _score(inp: ScoringInput, profile: ProfileSnapshot | None = None) -> float:
    return score_company(inp, profile or ProfileSnapshot.empty(), _WEIGHTS).score


def test_strong_match_scores_high_priority() -> None:
    result = score_company(
        ScoringInput(
            ai_domains=["llm", "rag"],
            has_internship=True,
            newest_job_posted_at=datetime.now(UTC) - timedelta(days=3),
            job_count=4,
            size_bucket="1-10",
            text="python pytorch llm rag langchain kubernetes",
            location="Bangalore",
            is_remote=True,
        ),
        ProfileSnapshot(target_ai_domains=["llm"], target_locations=["Bangalore"]),
        _WEIGHTS,
    )
    assert result.score >= 75
    assert result.priority == CompanyPriority.HIGH
    assert set(result.breakdown) == set(_WEIGHTS)


def test_weak_match_scores_low() -> None:
    result = score_company(
        ScoringInput(ai_domains=[], has_internship=False, job_count=0, size_bucket="1000+"),
        ProfileSnapshot.empty(),
        _WEIGHTS,
    )
    assert result.score < 50
    assert result.priority == CompanyPriority.LOW


def test_internship_beats_early_career_beats_nothing() -> None:
    base: dict[str, Any] = {"ai_domains": ["llm"], "job_count": 1, "size_bucket": "11-50"}
    intern = _score(ScoringInput(has_internship=True, **base))
    early = _score(ScoringInput(has_early_career=True, **base))
    neither = _score(ScoringInput(**base))
    assert intern > early > neither


def test_recency_decays() -> None:
    def s(days: int) -> float:
        return _score(
            ScoringInput(
                ai_domains=["llm"],
                job_count=1,
                newest_job_posted_at=datetime.now(UTC) - timedelta(days=days),
            )
        )

    assert s(5) > s(60) > s(200)


def test_missing_profile_still_rewards_ai_companies() -> None:
    with_ai = _score(ScoringInput(ai_domains=["cv"], job_count=1))
    without = _score(ScoringInput(ai_domains=[], job_count=1))
    assert with_ai > without


def test_score_is_bounded() -> None:
    everything = score_company(
        ScoringInput(
            ai_domains=["llm"],
            has_internship=True,
            newest_job_posted_at=datetime.now(UTC),
            job_count=9,
            size_bucket="1-10",
            text="python pytorch llm rag kubernetes rust",
            is_remote=True,
        ),
        ProfileSnapshot(target_ai_domains=["llm"]),
        _WEIGHTS,
    )
    assert 0 <= everything.score <= 100
