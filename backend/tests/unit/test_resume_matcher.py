"""Unit tests for the deterministic resume matcher (ADR-027)."""

from __future__ import annotations

from app.domains.outreach.matcher import match_resume_key

ALL = {"llm", "robotics", "cv", "nlp", "backend", "ml-infra", "general"}


def test_robotics_company_picks_robotics_resume() -> None:
    key = match_resume_key(
        available_keys=ALL,
        ai_domains=["robotics", "autonomous-driving"],
        stack=["ros", "c++"],
        job_title="Perception Engineer",
        default_key="general",
    )
    assert key == "robotics"


def test_llm_company_picks_an_llm_or_nlp_resume() -> None:
    key = match_resume_key(
        available_keys=ALL,
        ai_domains=["llm", "rag"],
        stack=["python", "pytorch"],
        job_title="LLM Infrastructure Intern",
        default_key="general",
    )
    assert key in {"llm", "nlp", "ml-infra"}


def test_priority_prefers_robotics_over_llm_when_both_match() -> None:
    key = match_resume_key(
        available_keys=ALL,
        ai_domains=["robotics", "llm"],
        stack=["slam", "rag"],
        job_title=None,
        default_key="general",
    )
    assert key == "robotics"


def test_falls_back_to_general_when_nothing_matches() -> None:
    key = match_resume_key(
        available_keys={"general"},
        ai_domains=["fintech"],
        stack=["excel"],
        job_title="Analyst",
        default_key=None,
    )
    assert key == "general"


def test_falls_back_to_default_key_when_general_missing() -> None:
    key = match_resume_key(
        available_keys={"backend"},
        ai_domains=["fintech"],
        stack=[],
        job_title=None,
        default_key="backend",
    )
    assert key == "backend"


def test_ignores_unavailable_keys() -> None:
    key = match_resume_key(
        available_keys={"backend", "general"},
        ai_domains=["cv"],
        stack=["vision", "detection"],
        job_title="Computer Vision Intern",
        default_key="general",
    )
    # cv resume is not uploaded -> must not be selected
    assert key == "general"
