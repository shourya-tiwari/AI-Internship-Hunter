"""Unit tests for contact scoring + the email-promotion compliance rule."""

from __future__ import annotations

from app.domains.contacts.discovery import choose_email, merge_candidates, score_contact
from app.domains.contacts.enums import RoleCategory


def _never_suppressed(_email: str) -> bool:
    return False


def test_score_prefers_decision_makers() -> None:
    cto = score_contact(
        role_category=RoleCategory.CTO, seniority="c_level", source_confidence=0.7, has_email=True
    )
    recruiter = score_contact(
        role_category=RoleCategory.RECRUITER, seniority="mid", source_confidence=0.7, has_email=True
    )
    other = score_contact(
        role_category=RoleCategory.OTHER, seniority="senior", source_confidence=0.7, has_email=False
    )
    assert cto > recruiter > other
    assert 0 <= other <= 100 and cto <= 100


def test_research_signal_and_email_raise_score() -> None:
    low = score_contact(
        role_category=RoleCategory.ENGINEERING_MANAGER,
        seniority="manager",
        source_confidence=0.5,
        has_email=False,
    )
    high = score_contact(
        role_category=RoleCategory.ENGINEERING_MANAGER,
        seniority="manager",
        source_confidence=0.5,
        has_email=True,
        research_signal=1.0,
    )
    assert high > low


def test_choose_email_never_promotes_a_bare_guess() -> None:
    guesses = [
        {
            "email": "jane.doe@acme.ai",
            "provider": "pattern",
            "confidence": 0.55,
            "verification_method": "mx",
            "verification_status": "unverified",
        },
        {
            "email": "jane@acme.ai",
            "provider": "pattern",
            "confidence": 0.35,
            "verification_method": "mx",
            "verification_status": "unverified",
        },
    ]
    assert choose_email(guesses, min_confidence=0.5, is_suppressed=_never_suppressed) is None


def test_choose_email_promotes_smtp_verified() -> None:
    rows = [
        {
            "email": "jane@acme.ai",
            "provider": "pattern",
            "confidence": 0.35,
            "verification_method": "mx",
            "verification_status": "unverified",
        },
        {
            "email": "jane.doe@acme.ai",
            "provider": "pattern",
            "confidence": 0.6,
            "verification_method": "smtp",
            "verification_status": "deliverable",
        },
    ]
    chosen = choose_email(rows, min_confidence=0.5, is_suppressed=_never_suppressed)
    assert chosen is not None and chosen.email == "jane.doe@acme.ai"
    assert chosen.status == "verified"


def test_choose_email_promotes_public_listing() -> None:
    rows = [
        {
            "email": "sam@acme.ai",
            "provider": "public_page",
            "confidence": 0.9,
            "verification_method": "public_listing",
            "verification_status": "unverified",
        },
    ]
    chosen = choose_email(rows, min_confidence=0.5, is_suppressed=_never_suppressed)
    assert chosen is not None and chosen.verification_method == "public_listing"


def test_choose_email_skips_suppressed() -> None:
    rows = [
        {
            "email": "sam@acme.ai",
            "provider": "public_page",
            "confidence": 0.9,
            "verification_method": "public_listing",
            "verification_status": "deliverable",
        },
    ]
    assert (
        choose_email(rows, min_confidence=0.5, is_suppressed=lambda e: e == "sam@acme.ai") is None
    )


def test_choose_email_rejects_invalid() -> None:
    rows = [
        {
            "email": "sam@acme.ai",
            "provider": "public_page",
            "confidence": 0.9,
            "verification_method": "public_listing",
            "verification_status": "invalid",
        },
    ]
    assert choose_email(rows, min_confidence=0.5, is_suppressed=_never_suppressed) is None


def test_merge_candidates_keeps_stronger_verification() -> None:
    existing = [
        {
            "email": "jane.doe@acme.ai",
            "provider": "pattern",
            "confidence": 0.55,
            "verification_method": "mx",
            "verification_status": "unverified",
        },
    ]
    incoming = [
        {
            "email": "jane.doe@acme.ai",
            "provider": "hunter",
            "confidence": 0.8,
            "verification_method": "smtp",
            "verification_status": "deliverable",
        },
        {
            "email": "jd@acme.ai",
            "provider": "pattern",
            "confidence": 0.2,
            "verification_method": "mx",
            "verification_status": "unverified",
        },
    ]
    merged = merge_candidates(existing, incoming)
    assert len(merged) == 2
    top = merged[0]
    assert top["email"] == "jane.doe@acme.ai" and top["verification_status"] == "deliverable"
