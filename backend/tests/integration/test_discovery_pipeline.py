"""Integration tests for the discovery pipeline: fetch -> dedup -> score -> persist."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.companies.models import Company, CompanySource
from app.domains.jobs.models import Job
from app.integrations.sources.base import BaseProvider, DiscoveryContext, RawCompany, RawJob
from app.pipelines.base import RunCancelled, new_run
from app.pipelines.discovery import DISCOVERY_KIND, run_discovery
from app.pipelines.models import RunStatus, RunTrigger, StageRun


class FakeProvider(BaseProvider):
    def __init__(self, key: str, companies: list[RawCompany], *, boom: bool = False) -> None:
        self.key = key
        self.kind = "ats"
        self._companies = companies
        self._boom = boom

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        if self._boom:
            raise RuntimeError("provider exploded")
        for company in self._companies:
            yield company


def _raw(name: str, domain: str, *, jobs: list[RawJob] | None = None, **kw) -> RawCompany:
    return RawCompany(
        name=name,
        domain=domain,
        website=f"https://{domain}",
        source_key=kw.pop("source_key", "fake"),
        external_id=kw.pop("external_id", domain),
        source_url=f"https://{domain}/careers",
        jobs=jobs or [],
        **kw,
    )


def _intern_job(url: str) -> RawJob:
    return RawJob(
        title="Machine Learning Intern",
        url=url,
        posted_at=datetime.now(UTC),
        ats_provider="greenhouse",
        ats_job_id=url.rsplit("/", 1)[-1],
    )


async def _run(session: Session, providers: list[BaseProvider], **kw):
    run = new_run(session, kind=DISCOVERY_KIND, trigger=RunTrigger.CLI.value)
    stats = await run_discovery(session, run, providers=providers, **kw)
    return stats, run


async def test_persists_companies_jobs_and_provenance(db_session: Session) -> None:
    provider = FakeProvider(
        "fake",
        [
            _raw(
                "Nova AI",
                "nova.ai",
                ai_domain_hints=["llm"],
                jobs=[_intern_job("https://nova.ai/j/1")],
            )
        ],
    )
    stats, run = await _run(db_session, [provider])

    assert stats["companies_new"] == 1
    assert stats["jobs_new"] == 1
    company = db_session.scalar(select(Company).where(Company.domain == "nova.ai"))
    assert company is not None
    assert company.first_source_key == "fake"
    assert company.discovery_score is not None and company.discovery_score > 0
    assert company.status == "discovered"

    source = db_session.scalar(select(CompanySource).where(CompanySource.company_id == company.id))
    assert source is not None and source.source_key == "fake"

    job = db_session.scalar(select(Job).where(Job.company_id == company.id))
    assert job is not None and job.is_internship is True

    assert run.status == RunStatus.SUCCESS
    assert run.stats["next"] == ["research"]


async def test_second_run_deduplicates(db_session: Session) -> None:
    company = _raw("Orbit", "orbit.dev", jobs=[_intern_job("https://orbit.dev/j/9")])
    await _run(db_session, [FakeProvider("fake", [company])])
    stats, _ = await _run(db_session, [FakeProvider("fake", [company])])

    assert stats["companies_new"] == 0
    assert stats["companies_updated"] == 1
    assert stats["jobs_new"] == 0
    assert stats["skipped_dupe"] == 1
    assert db_session.scalar(select(func.count()).select_from(Company)) == 1
    assert db_session.scalar(select(func.count()).select_from(Job)) == 1


async def test_same_company_from_two_providers_is_one_row(db_session: Session) -> None:
    a = FakeProvider("gh", [_raw("Pulse", "pulse.ai", source_key="gh", external_id="pulse")])
    b = FakeProvider("lv", [_raw("Pulse Inc", "pulse.ai", source_key="lv", external_id="pulse-lv")])
    stats, _ = await _run(db_session, [a, b])

    assert stats["companies_new"] == 1
    assert db_session.scalar(select(func.count()).select_from(Company)) == 1
    company = db_session.scalar(select(Company).where(Company.domain == "pulse.ai"))
    assert company is not None
    sources = db_session.scalars(
        select(CompanySource).where(CompanySource.company_id == company.id)
    ).all()
    assert {s.source_key for s in sources} == {"gh", "lv"}


async def test_one_failing_provider_yields_partial_run(db_session: Session) -> None:
    good = FakeProvider("good", [_raw("Quark", "quark.io")])
    bad = FakeProvider("bad", [], boom=True)
    stats, run = await _run(db_session, [good, bad])

    assert stats["providers_ok"] == 1
    assert stats["providers_failed"] == 1
    assert stats["companies_new"] == 1
    assert run.status == RunStatus.PARTIAL
    stages = {s.name: s.status for s in run.stage_runs}
    assert stages["provider:good"] == RunStatus.SUCCESS
    assert stages["provider:bad"] == RunStatus.FAILED


async def test_cancelled_run_stops_and_is_marked(db_session: Session) -> None:
    run = new_run(db_session, kind=DISCOVERY_KIND, trigger=RunTrigger.CLI.value)
    run.status = RunStatus.CANCELLED
    db_session.flush()

    with pytest.raises(RunCancelled):
        await run_discovery(db_session, run, providers=[FakeProvider("fake", [_raw("X", "x.io")])])
    # nothing persisted
    assert db_session.scalar(select(func.count()).select_from(Company)) == 0


async def test_stage_run_carries_stats(db_session: Session) -> None:
    provider = FakeProvider(
        "fake", [_raw("Rho", "rho.ai", jobs=[_intern_job("https://rho.ai/j/1")])]
    )
    _stats, run = await _run(db_session, [provider])
    stage = next(s for s in run.stage_runs if s.name == "provider:fake")
    assert stage.stats["companies_new"] == 1
    assert stage.stats["jobs_new"] == 1


async def test_stage_run_rows_exist_in_db(db_session: Session) -> None:
    _stats, run = await _run(db_session, [FakeProvider("fake", [_raw("Sig", "sig.ai")])])
    count = db_session.scalar(
        select(func.count()).select_from(StageRun).where(StageRun.pipeline_run_id == run.id)
    )
    assert count == 1
