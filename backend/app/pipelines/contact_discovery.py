"""The contact-discovery stage (M4, ADR-026).

Async fetch (people providers + email enrichment + verification are all I/O) then
a synchronous persist section that reuses ``ContactService.ingest`` and the sync
session (ADR-020 / ADR-023). Compliance rules (public-only, no guessed email
promoted, suppression, EU/UK review gate) live in the domain service; this stage
only orchestrates.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.events import (
    ENGINEERING_CONTACT_FOUND,
    WORK_EMAIL_FOUND,
    DomainEvent,
    publish,
)
from app.core.http import HttpFetcher, PoliteClient
from app.core.logging import get_logger
from app.domains.companies.enums import CompanyStatus
from app.domains.companies.models import Company
from app.domains.contacts.classification import classify_role
from app.domains.contacts.discovery import ContactIngest
from app.domains.contacts.enums import DECISION_MAKER_ROLES, EMAILABLE_STATUSES, RoleCategory
from app.domains.contacts.models import Contact
from app.domains.contacts.service import ContactService
from app.domains.jobs.models import Job
from app.domains.research.models import CompanyResearch
from app.domains.settings.service import SettingsService
from app.integrations.contacts.base import (
    BaseContactProvider,
    CompanyBrief,
    ContactCandidate,
    ContactDiscoveryContext,
)
from app.integrations.contacts.registry import enabled_providers as enabled_people_providers
from app.integrations.contacts.registry import provider_config as people_config
from app.integrations.enrichment.base import BaseEnrichmentProvider, EmailCandidate, EnrichmentQuery
from app.integrations.enrichment.registry import enabled_providers as enabled_enrichment_providers
from app.integrations.enrichment.registry import provider_config as enrichment_config
from app.integrations.enrichment.verify import EmailVerifier, build_verifier
from app.pipelines.base import RunTracker
from app.pipelines.models import PipelineRun

logger = get_logger(__name__)

CONTACT_DISCOVERY_KIND = "contact_discovery"

_EU_EEA_UK = frozenset(
    {
        "AT",
        "BE",
        "BG",
        "HR",
        "CY",
        "CZ",
        "DK",
        "EE",
        "FI",
        "FR",
        "DE",
        "GR",
        "HU",
        "IE",
        "IT",
        "LV",
        "LT",
        "LU",
        "MT",
        "NL",
        "PL",
        "PT",
        "RO",
        "SK",
        "SI",
        "ES",
        "SE",
        "IS",
        "LI",
        "NO",
        "GB",
        "UK",
    }
)
_RELEVANT_ROLES = DECISION_MAKER_ROLES | {RoleCategory.RECRUITER}
_MAX_CONTACTS_PER_COMPANY = 12


@dataclass(slots=True)
class _CompanyPlan:
    company_id: uuid.UUID
    brief: CompanyBrief
    job_texts: list[str]
    research_summary: str
    research_signal: float
    review_required: bool


@dataclass(slots=True)
class _PreparedContact:
    full_name: str
    role_title: str | None
    role_category: RoleCategory
    seniority: str
    linkedin_url: str | None
    github_url: str | None
    discovery_source: str
    provenance: list[dict[str, object]]
    email_candidates: list[dict[str, object]] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# target selection + grounding (sync)                                         #
# --------------------------------------------------------------------------- #


def _select_targets(
    session: Session, *, only_ids: list[uuid.UUID] | None, force: bool, limit: int
) -> list[Company]:
    stmt = select(Company).where(Company.deleted_at.is_(None))
    if only_ids is not None:
        return list(session.scalars(stmt.where(Company.id.in_(only_ids))).all())
    statuses = [CompanyStatus.RESEARCHED, CompanyStatus.CONTACT_PENDING]
    if force:
        statuses += [CompanyStatus.READY, CompanyStatus.IN_OUTREACH]
    stmt = (
        stmt.where(Company.status.in_(statuses))
        .order_by(Company.discovery_score.desc().nullslast(), Company.created_at)
        .limit(limit)
    )
    return list(session.scalars(stmt).all())


def _plan_company(session: Session, company: Company, *, eu_review: bool) -> _CompanyPlan:
    jobs = list(
        session.scalars(
            select(Job)
            .where(Job.company_id == company.id, Job.description.is_not(None))
            .order_by(Job.posted_at.desc().nullslast())
            .limit(8)
        ).all()
    )
    research = session.scalar(
        select(CompanyResearch).where(CompanyResearch.company_id == company.id)
    )
    summary = ""
    if research is not None:
        summary = str((research.overview or {}).get("what_they_build", ""))[:400]
    signal = float(company.discovery_score or 0.0) / 100.0
    review = eu_review and (company.hq_country or "").upper() in _EU_EEA_UK
    return _CompanyPlan(
        company_id=company.id,
        brief=CompanyBrief(
            name=company.name,
            domain=company.domain,
            website=company.website,
            careers_url=company.careers_url,
            hq_country=company.hq_country,
        ),
        job_texts=[j.description or "" for j in jobs],
        research_summary=summary,
        research_signal=signal,
        review_required=review,
    )


# --------------------------------------------------------------------------- #
# fetch (async)                                                               #
# --------------------------------------------------------------------------- #


async def _gather_people(
    plan: _CompanyPlan,
    providers: list[BaseContactProvider],
    client: HttpFetcher,
    settings_map: dict[str, Any],
) -> list[ContactCandidate]:
    results = await asyncio.gather(
        *(_collect_people(p, plan, client, settings_map) for p in providers),
        return_exceptions=True,
    )
    out: list[ContactCandidate] = []
    for provider, result in zip(providers, results, strict=True):
        if isinstance(result, BaseException):
            logger.warning("contact_provider_failed", provider=provider.key, error=str(result))
            continue
        out.extend(result)
    return _dedupe_people(out)


async def _collect_people(
    provider: BaseContactProvider,
    plan: _CompanyPlan,
    client: HttpFetcher,
    settings_map: dict[str, Any],
) -> list[ContactCandidate]:
    ctx = ContactDiscoveryContext(
        client=client,
        company=plan.brief,
        config=people_config(settings_map, provider.key),
        job_texts=plan.job_texts,
        research_summary=plan.research_summary,
    )
    return [c async for c in provider.discover(ctx)]


def _dedupe_people(candidates: list[ContactCandidate]) -> list[ContactCandidate]:
    from app.core.dedup import normalize_linkedin_url, normalize_name_key

    by_key: dict[str, ContactCandidate] = {}
    for cand in candidates:
        li = normalize_linkedin_url(cand.linkedin_url)
        key = li or (normalize_name_key(cand.full_name) if cand.full_name else "")
        if not key:
            # a bare email with no name (e.g. hiring@acme.ai from a JD)
            key = (cand.email or "").lower()
        if not key:
            continue
        existing = by_key.get(key)
        if existing is None or cand.confidence > existing.confidence:
            by_key[key] = cand
    return list(by_key.values())


async def _enrich_and_verify(
    person: ContactCandidate,
    plan: _CompanyPlan,
    providers: list[BaseEnrichmentProvider],
    verifier: EmailVerifier,
    settings_map: dict[str, Any],
) -> list[dict[str, object]]:
    raw: list[EmailCandidate] = []

    # a public listing address on the company's own site is authoritative
    if person.email:
        raw.append(
            EmailCandidate(
                email=person.email,
                provider="public_page",
                confidence=0.9,
                verification_method="public_listing",
                verification_status="unverified",
                provenance=person.provenance or f"listed on {person.source_url or 'company site'}",
            )
        )

    if person.full_name and plan.brief.domain:
        for provider in providers:
            q = EnrichmentQuery(
                full_name=person.full_name,
                domain=plan.brief.domain,
                company_name=plan.brief.name,
                role_title=person.role_title,
                config=enrichment_config(settings_map, provider.key),
            )
            try:
                async for candidate in provider.find_emails(q):
                    raw.append(candidate)
            except Exception as exc:  # a broken provider must not sink the person
                logger.warning("enrichment_provider_failed", provider=provider.key, error=str(exc))

    verified: dict[str, dict[str, object]] = {}
    for candidate in raw:
        email = candidate.normalized()
        if not email or email in verified:
            continue
        result = await verifier.verify(email)
        method = candidate.verification_method
        status = candidate.verification_status
        if method != "public_listing":
            method = result.method
            status = result.status
        elif result.status == "invalid":
            status = "invalid"
        verified[email] = {
            "email": email,
            "provider": candidate.provider,
            "confidence": round(float(candidate.confidence), 3),
            "verification_method": method,
            "verification_status": status,
            "verified_at": result.checked_at,
            "provenance": candidate.provenance,
            "mx_host": result.mx_host,
            "is_role_account": result.is_role_account,
        }
    return list(verified.values())


# --------------------------------------------------------------------------- #
# stage entrypoint                                                            #
# --------------------------------------------------------------------------- #


async def run_contact_discovery(
    session: Session,
    run: PipelineRun,
    *,
    company_ids: list[str] | None = None,
    force: bool = False,
    people_providers: list[BaseContactProvider] | None = None,
    enrichment_providers: list[BaseEnrichmentProvider] | None = None,
    verifier: EmailVerifier | None = None,
    client: HttpFetcher | None = None,
) -> dict[str, object]:
    tracker = RunTracker(session, run)
    settings_map = SettingsService(session).get_effective_map()
    limit = int(settings_map.get("contacts.discovery_batch_limit", 20))
    eu_review = bool(settings_map.get("contacts.eu_review_required", True))

    only_ids = [uuid.UUID(c) for c in company_ids] if company_ids else None
    targets = _select_targets(session, only_ids=only_ids, force=force, limit=limit)
    plans = [_plan_company(session, c, eu_review=eu_review) for c in targets]

    if people_providers is None:
        people_providers = enabled_people_providers(settings_map)
    if enrichment_providers is None:
        enrichment_providers = enabled_enrichment_providers(settings_map)
    if verifier is None:
        verifier = build_verifier(settings_map)

    totals: Counter[str] = Counter()
    totals["companies_selected"] = len(plans)
    prepared: dict[uuid.UUID, list[_PreparedContact]] = {}

    owns_client = client is None
    client = client or PoliteClient()
    try:
        for plan in plans:
            tracker.ensure_not_cancelled()
            people = await _gather_people(plan, people_providers, client, settings_map)
            kept: list[_PreparedContact] = []
            for person in people[: _MAX_CONTACTS_PER_COMPANY * 2]:
                if not person.full_name:
                    continue
                classification = classify_role(person.role_title)
                relevant = classification.role_category in _RELEVANT_ROLES
                if not relevant and not person.email:
                    continue
                candidates = await _enrich_and_verify(
                    person, plan, enrichment_providers, verifier, settings_map
                )
                if not relevant and not any(
                    c.get("verification_method") == "public_listing" for c in candidates
                ):
                    continue
                kept.append(
                    _PreparedContact(
                        full_name=person.full_name,
                        role_title=person.role_title,
                        role_category=classification.role_category,
                        seniority=classification.seniority,
                        linkedin_url=person.linkedin_url,
                        github_url=person.github_url,
                        discovery_source=person.source_key or "site_pages",
                        provenance=[_provenance_entry(person)],
                        email_candidates=candidates,
                    )
                )
            prepared[plan.company_id] = kept[:_MAX_CONTACTS_PER_COMPANY]
            totals["candidates_found"] += len(kept)
    finally:
        if owns_client:
            await client.aclose()

    # -- persist (sync) --------------------------------------------------------
    service = ContactService(session)
    plan_by_id = {p.company_id: p for p in plans}
    for company in targets:
        tracker.ensure_not_cancelled()
        plan = plan_by_id[company.id]
        with tracker.stage(f"company:{company.slug}") as outcome:
            created = promoted = review = 0
            for prep in prepared.get(company.id, []):
                if not prep.full_name:
                    continue
                result = service.ingest(
                    ContactIngest(
                        company_id=company.id,
                        full_name=prep.full_name,
                        role_title=prep.role_title,
                        role_category=prep.role_category,
                        seniority=prep.seniority,
                        linkedin_url=prep.linkedin_url,
                        github_url=prep.github_url,
                        discovery_source=prep.discovery_source,
                        provenance=prep.provenance,
                        email_candidates=prep.email_candidates,
                        review_required=plan.review_required,
                        research_signal=plan.research_signal,
                    )
                )
                created += int(result.created)
                promoted += int(result.email_promoted)
                review += int(result.review_required)
                if result.created and prep.role_category in _RELEVANT_ROLES:
                    publish(
                        DomainEvent(
                            name=ENGINEERING_CONTACT_FOUND,
                            title=f"{prep.full_name} at {company.name}",
                            summary=f"{prep.role_title or prep.role_category.value}",
                            entity_type="company",
                            entity_id=str(company.id),
                            payload={
                                "company": company.name,
                                "name": prep.full_name,
                                "role": prep.role_title,
                                "dedup": f"contact:{result.contact_id}",
                            },
                        ),
                        session,
                    )
                if result.email_promoted:
                    contact = session.get(Contact, result.contact_id)
                    publish(
                        DomainEvent(
                            name=WORK_EMAIL_FOUND,
                            title=f"Verified email for {prep.full_name}",
                            summary=(contact.email if contact else "") or "",
                            entity_type="company",
                            entity_id=str(company.id),
                            payload={
                                "company": company.name,
                                "name": prep.full_name,
                                "email": contact.email if contact else None,
                                "dedup": f"work_email:{result.contact_id}",
                            },
                        ),
                        session,
                    )
            totals["contacts_new"] += created
            totals["emails_verified"] += promoted
            totals["review_required"] += review
            _advance_company_status(session, company)
            outcome.stats.update(
                {"contacts_new": created, "emails_verified": promoted, "review_required": review}
            )

    emailable = totals["emails_verified"]
    stats: dict[str, object] = {
        "companies_selected": totals["companies_selected"],
        "candidates_found": totals["candidates_found"],
        "contacts_new": totals["contacts_new"],
        "emails_verified": emailable,
        "review_required": totals["review_required"],
    }
    tracker.finalize(stats, next_stages=["outreach-gen"] if emailable else [])
    return stats


def _advance_company_status(session: Session, company: Company) -> None:
    has_emailable = session.scalar(
        select(func.count())
        .select_from(Contact)
        .where(
            Contact.company_id == company.id,
            Contact.deleted_at.is_(None),
            Contact.is_decision_maker.is_(True),
            Contact.email_status.in_([s.value for s in EMAILABLE_STATUSES]),
            or_(Contact.review_status == "ok", Contact.review_status == "cleared"),
        )
    )
    if has_emailable and company.status in (
        CompanyStatus.RESEARCHED,
        CompanyStatus.CONTACT_PENDING,
    ):
        company.status = CompanyStatus.READY
    elif company.status == CompanyStatus.RESEARCHED:
        company.status = CompanyStatus.CONTACT_PENDING
    session.flush()


def _provenance_entry(person: ContactCandidate) -> dict[str, object]:
    return {
        "source_key": person.source_key or "site_pages",
        "url": person.source_url,
        "note": person.provenance,
        "confidence": person.confidence,
        "seen_at": datetime.now(UTC).isoformat(),
    }


def run_contact_discovery_sync(
    session: Session,
    run: PipelineRun,
    *,
    company_ids: list[str] | None = None,
    force: bool = False,
) -> dict[str, object]:
    """Blocking wrapper for the CLI and Celery."""
    return asyncio.run(run_contact_discovery(session, run, company_ids=company_ids, force=force))


# --------------------------------------------------------------------------- #
# single-contact re-verification (POST /contacts/{id}/verify-email)           #
# --------------------------------------------------------------------------- #


async def reverify_contact(
    session: Session,
    contact_id: uuid.UUID,
    *,
    enrichment_providers: list[BaseEnrichmentProvider] | None = None,
    verifier: EmailVerifier | None = None,
) -> None:
    """Re-run enrichment + verification for one contact and re-promote its email."""
    contact = session.get(Contact, contact_id)
    if contact is None:
        raise ValueError(f"no contact {contact_id}")
    company = session.get(Company, contact.company_id)
    settings_map = SettingsService(session).get_effective_map()
    if enrichment_providers is None:
        enrichment_providers = enabled_enrichment_providers(settings_map)
    if verifier is None:
        verifier = build_verifier(settings_map)

    domain = (company.domain if company else None) or ""
    person = ContactCandidate(
        full_name=contact.full_name,
        role_title=contact.role_title,
        linkedin_url=contact.linkedin_url,
        email=None,
        source_key=contact.discovery_source or "manual",
    )
    plan = _CompanyPlan(
        company_id=contact.company_id,
        brief=CompanyBrief(name=company.name if company else "", domain=domain),
        job_texts=[],
        research_summary="",
        research_signal=0.0,
        review_required=False,
    )
    seeds = list(contact.email_candidates or [])
    if contact.email:
        seeds.append(
            {
                "email": contact.email,
                "provider": contact.email_source or "pattern",
                "confidence": 0.5,
            }
        )
    fresh = await _enrich_and_verify(person, plan, enrichment_providers, verifier, settings_map)
    reverified = await _verify_existing(seeds, verifier)
    ContactService(session).record_verification(contact_id, [*reverified, *fresh])


async def _verify_existing(
    rows: list[dict[str, object]], verifier: EmailVerifier
) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    seen: set[str] = set()
    for row in rows:
        email = str(row.get("email", "")).strip().lower()
        if not email or email in seen:
            continue
        seen.add(email)
        result = await verifier.verify(email)
        method = str(row.get("verification_method", "none"))
        status = row.get("verification_status")
        if method != "public_listing":
            method = result.method
            status = result.status
        elif result.status == "invalid":
            status = "invalid"
        out.append(
            {
                **row,
                "email": email,
                "verification_method": method,
                "verification_status": status,
                "verified_at": result.checked_at,
            }
        )
    return out


def reverify_contact_sync(session: Session, contact_id: uuid.UUID) -> None:
    asyncio.run(reverify_contact(session, contact_id))
