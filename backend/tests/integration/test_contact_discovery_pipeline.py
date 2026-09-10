"""Integration tests for the contact-discovery stage."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.suppression.models import SuppressionReason
from app.domains.suppression.service import SuppressionService
from app.integrations.contacts.base import ContactCandidate
from app.integrations.enrichment.base import EmailCandidate
from app.pipelines.base import new_run
from app.pipelines.contact_discovery import CONTACT_DISCOVERY_KIND, run_contact_discovery
from app.pipelines.models import RunTrigger
from tests.fakes.enrichment import FakeContactProvider, FakeEmailVerifier, FakeEnrichmentProvider
from tests.fakes.http import FakeHTTPClient


def _company(session: Session, **kw: object) -> Company:
    n = session.scalar(select(func.count()).select_from(Company)) or 0
    defaults: dict[str, object] = {
        "name": "Acme AI",
        "slug": f"acme-{n}",
        "domain": kw.pop("domain", "acme.ai"),
        "website": "https://acme.ai",
        "ai_domains": ["llm"],
        "status": "researched",
        "discovery_score": 80,
    }
    defaults.update(kw)
    company = Company(**defaults)
    session.add(company)
    session.flush()
    return company


def _cto() -> ContactCandidate:
    return ContactCandidate(
        full_name="Priya Nair",
        role_title="Co-Founder & CTO",
        linkedin_url="https://www.linkedin.com/in/priya-nair",
        source_key="site_pages",
        source_url="https://acme.ai/team",
        provenance="listed on https://acme.ai/team",
        confidence=0.7,
    )


async def _run(
    session: Session,
    *,
    people: list[ContactCandidate] | None = None,
    emails: dict[str, list[EmailCandidate]] | None = None,
    verifier: FakeEmailVerifier | None = None,
    company_ids: list[str] | None = None,
    force: bool = False,
) -> dict:
    run = new_run(session, kind=CONTACT_DISCOVERY_KIND, trigger=RunTrigger.CLI.value)
    return await run_contact_discovery(
        session,
        run,
        company_ids=company_ids,
        force=force,
        people_providers=[FakeContactProvider(people if people is not None else [_cto()])],
        enrichment_providers=[FakeEnrichmentProvider(emails or {})],
        verifier=verifier or FakeEmailVerifier(),
        client=FakeHTTPClient(),
    )


async def test_discovers_decision_maker_and_promotes_verified_email(db_session: Session) -> None:
    company = _company(db_session)
    emails = {
        "Priya Nair": [
            EmailCandidate(email="priya.nair@acme.ai", provider="pattern", confidence=0.6)
        ]
    }
    verifier = FakeEmailVerifier({"priya.nair@acme.ai": "deliverable"})

    stats = await _run(db_session, emails=emails, verifier=verifier, company_ids=[str(company.id)])

    assert stats["contacts_new"] == 1
    assert stats["emails_verified"] == 1
    contact = db_session.scalar(select(Contact).where(Contact.company_id == company.id))
    assert contact is not None
    assert contact.full_name == "Priya Nair"
    assert contact.role_category == "co_founder" and contact.is_decision_maker
    assert contact.email == "priya.nair@acme.ai"
    assert contact.email_status == "verified"
    assert contact.email_candidates and contact.provenance
    db_session.refresh(company)
    assert company.status == "ready"


async def test_unverified_guess_is_not_promoted(db_session: Session) -> None:
    company = _company(db_session)
    emails = {
        "Priya Nair": [
            EmailCandidate(email="priya.nair@acme.ai", provider="pattern", confidence=0.6)
        ]
    }
    verifier = FakeEmailVerifier({"priya.nair@acme.ai": "unverified"})

    stats = await _run(db_session, emails=emails, verifier=verifier, company_ids=[str(company.id)])

    assert stats["contacts_new"] == 1
    assert stats["emails_verified"] == 0
    contact = db_session.scalar(select(Contact).where(Contact.company_id == company.id))
    assert contact is not None and contact.email is None
    assert contact.email_status == "guessed"  # candidates exist, none usable
    assert contact.email_candidates  # but the evidence trail is kept
    db_session.refresh(company)
    assert company.status == "contact_pending"


async def test_public_listing_email_is_promoted(db_session: Session) -> None:
    company = _company(db_session)
    person = ContactCandidate(
        full_name="Sam Okafor",
        role_title="Head of Engineering",
        email="sam@acme.ai",
        source_key="site_pages",
        source_url="https://acme.ai/team",
        provenance="listed on https://acme.ai/team",
    )
    stats = await _run(
        db_session,
        people=[person],
        verifier=FakeEmailVerifier({"sam@acme.ai": "unverified"}),
        company_ids=[str(company.id)],
    )
    assert stats["emails_verified"] == 1
    contact = db_session.scalar(select(Contact).where(Contact.company_id == company.id))
    assert contact is not None and contact.email == "sam@acme.ai"
    assert contact.email_verification_method == "public_listing"


async def test_suppressed_domain_yields_contact_but_no_email(db_session: Session) -> None:
    company = _company(db_session)
    SuppressionService(db_session).suppress_domain("acme.ai", SuppressionReason.MANUAL)
    db_session.flush()
    emails = {
        "Priya Nair": [
            EmailCandidate(email="priya.nair@acme.ai", provider="pattern", confidence=0.9)
        ]
    }
    stats = await _run(
        db_session,
        emails=emails,
        verifier=FakeEmailVerifier({"priya.nair@acme.ai": "deliverable"}),
        company_ids=[str(company.id)],
    )
    assert stats["contacts_new"] == 1
    assert stats["emails_verified"] == 0
    contact = db_session.scalar(select(Contact).where(Contact.company_id == company.id))
    assert contact is not None and contact.email is None


async def test_eu_company_contacts_flagged_for_review(db_session: Session) -> None:
    company = _company(db_session, hq_country="DE")
    emails = {
        "Priya Nair": [
            EmailCandidate(email="priya.nair@acme.ai", provider="pattern", confidence=0.9)
        ]
    }
    stats = await _run(
        db_session,
        emails=emails,
        verifier=FakeEmailVerifier({"priya.nair@acme.ai": "deliverable"}),
        company_ids=[str(company.id)],
    )
    assert stats["review_required"] == 1
    contact = db_session.scalar(select(Contact).where(Contact.company_id == company.id))
    assert contact is not None and contact.review_status == "review_required"
    # a review-required contact does not move the company to "ready"
    db_session.refresh(company)
    assert company.status != "ready"


async def test_rerun_is_idempotent(db_session: Session) -> None:
    company = _company(db_session)
    emails = {
        "Priya Nair": [
            EmailCandidate(email="priya.nair@acme.ai", provider="pattern", confidence=0.6)
        ]
    }
    verifier = FakeEmailVerifier({"priya.nair@acme.ai": "deliverable"})
    await _run(db_session, emails=emails, verifier=verifier, company_ids=[str(company.id)])
    stats = await _run(
        db_session, emails=emails, verifier=verifier, company_ids=[str(company.id)], force=True
    )
    assert stats["contacts_new"] == 0
    assert db_session.scalar(select(func.count()).select_from(Contact)) == 1


async def test_auto_selects_researched_companies(db_session: Session) -> None:
    company = _company(db_session, domain="pick.ai", slug="pick-ai")
    _company(db_session, domain="skip.ai", slug="skip-ai", status="closed")
    stats = await _run(db_session)  # no explicit ids
    assert stats["companies_selected"] == 1
    assert db_session.scalar(select(Contact.company_id).where(Contact.company_id == company.id))
