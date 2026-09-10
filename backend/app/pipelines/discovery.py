"""The discovery stage: fan-out over providers, then normalize / dedup / score / persist.

Fetching is concurrent and async (I/O-bound); persistence is a single synchronous
section that reuses the M1 repositories and the sync session (ADR-020 / ADR-023).
"""

from __future__ import annotations

import asyncio
import uuid
from collections import Counter

from sqlalchemy.orm import Session

from app.core.discovery import ProfileSnapshot
from app.core.events import INTERNSHIP_DISCOVERED, DomainEvent, publish
from app.core.http import PoliteClient
from app.core.logging import get_logger
from app.domains.companies.enums import AI_DOMAINS, CompanyPriority
from app.domains.companies.scoring import ScoringInput, score_company
from app.domains.companies.service import CompanyIngest, CompanyService
from app.domains.jobs.service import JobIngest, JobService
from app.domains.profile.repository import ProfileRepository
from app.domains.settings.service import SettingsService
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany
from app.integrations.sources.registry import enabled_providers, provider_config
from app.pipelines.base import RunTracker
from app.pipelines.models import PipelineRun

logger = get_logger(__name__)

DISCOVERY_KIND = "daily_discovery"

_SIZE_BUCKETS = (
    (10, "1-10"),
    (50, "11-50"),
    (200, "51-200"),
    (500, "201-500"),
    (1000, "501-1000"),
)
_EARLY_CAREER_HINTS = (
    "new grad",
    "new-grad",
    "junior",
    "entry level",
    "entry-level",
    "early career",
)


def _size_bucket(headcount: int | None) -> str | None:
    if not headcount or headcount < 1:
        return None
    for upper, label in _SIZE_BUCKETS:
        if headcount <= upper:
            return label
    return "1000+"


def _profile_snapshot(session: Session) -> ProfileSnapshot:
    profile = ProfileRepository(session).get()
    if profile is None:
        return ProfileSnapshot.empty()
    prefs = profile.exclusions or {}
    return ProfileSnapshot(
        target_roles=list(profile.target_roles or []),
        target_locations=list(profile.target_locations or []),
        target_ai_domains=[d for d in prefs.get("ai_domains", []) if d in AI_DOMAINS],
        skills=[str(s.get("name", "")).lower() for s in (profile.skills or []) if s.get("name")],
    )


def _score(
    raw: RawCompany, profile: ProfileSnapshot, weights: dict[str, float]
) -> tuple[float, CompanyPriority]:
    jobs = raw.jobs
    newest = max((j.posted_at for j in jobs if j.posted_at), default=None)
    text = " ".join(
        filter(None, [raw.description, *(j.title for j in jobs), " ".join(raw.tech_hints)])
    )
    titles = [j.title.lower() for j in jobs]
    result = score_company(
        ScoringInput(
            ai_domains=raw.ai_domain_hints,
            has_internship=any("intern" in t for t in titles),
            has_early_career=any(h in t for t in titles for h in _EARLY_CAREER_HINTS),
            newest_job_posted_at=newest,
            job_count=len(jobs),
            size_bucket=_size_bucket(raw.size_hint),
            text=text,
            location=raw.location,
            is_remote=any(bool(j.is_remote) for j in jobs),
        ),
        profile,
        weights,
    )
    return result.score, result.priority


async def _collect(provider: BaseProvider, ctx: DiscoveryContext) -> list[RawCompany]:
    return [company async for company in provider.discover(ctx)]


async def run_discovery(
    session: Session,
    run: PipelineRun,
    *,
    provider_keys: list[str] | None = None,
    providers: list[BaseProvider] | None = None,
) -> dict[str, object]:
    """Execute discovery for ``run`` (already persisted with status ``running``).

    ``providers`` overrides the registry lookup - used by tests.
    """
    tracker = RunTracker(session, run)
    settings_map = SettingsService(session).get_effective_map()
    weights = settings_map.get("scoring.weights", {})
    profile = _profile_snapshot(session)
    if providers is None:
        providers = enabled_providers(settings_map, only=provider_keys)

    totals: Counter[str] = Counter()
    companies_seen: set[uuid.UUID] = set()

    async with PoliteClient() as client:
        fetched = await asyncio.gather(
            *(
                _collect(
                    provider,
                    DiscoveryContext(
                        client=client,
                        config=provider_config(settings_map, provider.key),
                        profile=profile,
                    ),
                )
                for provider in providers
            ),
            return_exceptions=True,
        )

    for provider, result in zip(providers, fetched, strict=True):
        tracker.ensure_not_cancelled()
        with tracker.stage(f"provider:{provider.key}") as outcome:
            if isinstance(result, BaseException):
                raise result
            totals["companies_found"] += len(result)
            _persist(
                session,
                result,
                weights=weights,
                profile=profile,
                totals=totals,
                companies_seen=companies_seen,
                outcome_stats=outcome.stats,
            )
            totals["providers_ok"] += 1

    stats: dict[str, object] = {
        "providers_ok": totals["providers_ok"],
        "providers_failed": len(providers) - totals["providers_ok"],
        "companies_found": totals["companies_found"],
        "companies_new": totals["companies_new"],
        "companies_updated": len(companies_seen) - totals["companies_new"],
        "jobs_new": totals["jobs_new"],
        "skipped_dupe": totals["skipped_dupe"],
    }
    tracker.finalize(stats, next_stages=["research"] if totals["companies_new"] else [])
    return stats


def _persist(
    session: Session,
    raw_companies: list[RawCompany],
    *,
    weights: dict[str, float],
    profile: ProfileSnapshot,
    totals: Counter[str],
    companies_seen: set[uuid.UUID],
    outcome_stats: dict[str, int],
) -> None:
    company_service = CompanyService(session)
    job_service = JobService(session)
    local: Counter[str] = Counter()

    for raw in raw_companies:
        score, priority = _score(raw, profile, weights)
        result = company_service.ingest(
            CompanyIngest(
                name=raw.name,
                source_key=raw.source_key,
                source_external_id=raw.external_id,
                source_url=raw.source_url,
                website=raw.website,
                domain=raw.domain,
                careers_url=raw.careers_url,
                linkedin_url=raw.linkedin_url,
                location=raw.location,
                hq_country=raw.hq_country,
                size_bucket=_size_bucket(raw.size_hint),
                ai_domains=[d for d in raw.ai_domain_hints if d in AI_DOMAINS],
                raw_payload=raw.raw or None,
                score=score,
                priority=priority,
            )
        )
        companies_seen.add(result.company.id)
        if result.created:
            totals["companies_new"] += 1
            local["companies_new"] += 1

        for raw_job in raw.jobs:
            if not raw_job.url or not raw_job.title:
                continue
            _job, created = job_service.ingest(
                JobIngest(
                    company_id=result.company.id,
                    title=raw_job.title,
                    url=raw_job.url,
                    location=raw_job.location,
                    is_remote=raw_job.is_remote,
                    employment_type=raw_job.employment_type,
                    description=raw_job.description,
                    posted_at=raw_job.posted_at,
                    ats_provider=raw_job.ats_provider,
                    ats_job_id=raw_job.ats_job_id,
                )
            )
            if created:
                totals["jobs_new"] += 1
                local["jobs_new"] += 1
                if "intern" in raw_job.title.lower():
                    publish(
                        DomainEvent(
                            name=INTERNSHIP_DISCOVERED,
                            title=f"Internship at {result.company.name}",
                            summary=f"{raw_job.title} — {raw_job.location or 'location n/a'}",
                            entity_type="company",
                            entity_id=str(result.company.id),
                            payload={
                                "company": result.company.name,
                                "job_title": raw_job.title,
                                "job_url": raw_job.url,
                                "dedup": f"internship:{raw_job.url}",
                            },
                        ),
                        session,
                    )
            else:
                totals["skipped_dupe"] += 1

    outcome_stats.update(
        {
            "companies": len(raw_companies),
            "companies_new": local["companies_new"],
            "jobs_new": local["jobs_new"],
        }
    )


def run_discovery_sync(
    session: Session, run: PipelineRun, *, provider_keys: list[str] | None = None
) -> dict[str, object]:
    """Blocking wrapper for the CLI and Celery."""
    return asyncio.run(run_discovery(session, run, provider_keys=provider_keys))
