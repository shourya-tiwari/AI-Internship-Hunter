"""Integration tests for the research stage: select -> ground -> generate -> persist."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.ai.models import LlmCall
from app.domains.companies.models import Company
from app.domains.research.models import CompanyResearch, CompanyResearchVersion
from app.domains.settings.service import SettingsService
from app.integrations.llm.router import LLMRouter
from app.pipelines.base import new_run
from app.pipelines.models import RunTrigger
from app.pipelines.research import RESEARCH_KIND, run_research
from tests.fakes.http import FakeHTTPClient
from tests.fakes.llm import VALID_RESEARCH, FakeLLMProvider, ScriptedProvider, ok_result


def _router(provider: Any = None) -> LLMRouter:
    return LLMRouter(
        routing={"research": "fake:m", "why_company": "fake:m"},
        providers={"fake": provider or FakeLLMProvider()},
        offline=False,
        retries=0,
    )


def _company(session: Session, **kw: object) -> Company:
    n = session.scalar(select(func.count()).select_from(Company)) or 0
    defaults: dict[str, object] = {
        "name": "Nova AI",
        "slug": f"nova-{n}",
        "domain": kw.pop("domain", "nova.ai"),
        "website": "https://nova.ai",
        "ai_domains": ["llm"],
        "status": "discovered",
    }
    defaults.update(kw)
    company = Company(**defaults)
    session.add(company)
    session.flush()
    return company


async def _run(
    session: Session,
    *,
    provider: Any = None,
    company_ids: list[str] | None = None,
    force: bool = False,
) -> dict:
    run = new_run(session, kind=RESEARCH_KIND, trigger=RunTrigger.CLI.value)
    return await run_research(
        session,
        run,
        router=_router(provider),
        client=FakeHTTPClient(),
        company_ids=company_ids,
        force=force,
    )


async def test_generates_and_persists_research(db_session: Session) -> None:
    company = _company(db_session)
    stats = await _run(db_session, company_ids=[str(company.id)])

    assert stats["researched"] == 1
    assert stats["failed"] == 0

    research = db_session.scalar(
        select(CompanyResearch).where(CompanyResearch.company_id == company.id)
    )
    assert research is not None
    assert research.overview["what_they_build"]
    assert research.why_this_company["bullets"]
    assert research.sources
    assert research.prompt_version == "research_v1"

    db_session.refresh(company)
    assert company.status == "researched"

    call = db_session.scalar(select(LlmCall).where(LlmCall.company_id == company.id))
    assert call is not None and call.status == "ok" and call.purpose == "research"


async def test_promotes_hot_fields(db_session: Session) -> None:
    company = _company(db_session, ai_domains=[], has_internships=None)
    await _run(db_session, company_ids=[str(company.id)])

    db_session.refresh(company)
    assert company.status == "researched"
    assert company.has_internships is True
    assert set(company.ai_domains) >= {"llm"}  # promoted from technical.ai_focus


async def test_cache_hit_on_rerun_costs_zero(db_session: Session) -> None:
    company = _company(db_session)
    provider = FakeLLMProvider()
    await _run(db_session, provider=provider, company_ids=[str(company.id)])
    calls_after_first = len(provider.calls)
    llm_rows_first = db_session.scalar(select(func.count()).select_from(LlmCall))

    stats = await _run(db_session, provider=provider, company_ids=[str(company.id)], force=True)

    assert stats["cached"] == 1
    assert stats["cost_usd"] == 0
    assert len(provider.calls) == calls_after_first  # model not called again
    assert db_session.scalar(select(func.count()).select_from(LlmCall)) == llm_rows_first
    research = db_session.scalar(
        select(CompanyResearch).where(CompanyResearch.company_id == company.id)
    )
    assert research is not None and float(research.cost_usd or 0) == 0.0


async def test_malformed_output_fails_item_without_partial_row(db_session: Session) -> None:
    company = _company(db_session)
    provider = FakeLLMProvider(research="this is not json", default="this is not json")
    stats = await _run(db_session, provider=provider, company_ids=[str(company.id)])

    assert stats["failed"] == 1
    assert stats["researched"] == 0
    assert db_session.scalar(select(func.count()).select_from(CompanyResearch)) == 0
    call = db_session.scalar(select(LlmCall).where(LlmCall.company_id == company.id))
    assert call is not None and call.status == "failed"


async def test_repair_retry_recovers(db_session: Session) -> None:
    company = _company(db_session)
    scripted = ScriptedProvider(
        "fake",
        [ok_result(content="not json"), ok_result(content=json.dumps(VALID_RESEARCH))],
    )
    stats = await _run(db_session, provider=scripted, company_ids=[str(company.id)])

    assert stats["researched"] == 1
    call = db_session.scalar(select(LlmCall).where(LlmCall.company_id == company.id))
    assert call is not None and call.status == "repaired"


async def test_budget_exceeded_halts_batch(db_session: Session) -> None:
    SettingsService(db_session).apply({"ai.monthly_budget_usd": 0.5})
    db_session.add(
        LlmCall(
            purpose="research",
            model="x",
            prompt_version="research_v1",
            cache_key="seed-spend",
            cost_usd=1.0,
            status="ok",
        )
    )
    db_session.flush()
    c1 = _company(db_session, domain="a.ai")
    c2 = _company(db_session, domain="b.ai")

    stats = await _run(db_session, company_ids=[str(c1.id), str(c2.id)])

    assert stats["halted"] == "budget_exceeded"
    assert stats["researched"] == 0
    assert db_session.scalar(select(func.count()).select_from(CompanyResearch)) == 0


async def test_rerun_after_context_change_versions_previous(db_session: Session) -> None:
    company = _company(db_session)
    pages = {"https://nova.ai": "<html><body>" + "Nova builds LLM tools. " * 20 + "</body></html>"}

    run1 = new_run(db_session, kind=RESEARCH_KIND, trigger=RunTrigger.CLI.value)
    await run_research(
        db_session,
        run1,
        router=_router(),
        client=FakeHTTPClient(pages),
        company_ids=[str(company.id)],
    )

    pages["https://nova.ai"] = "<html><body>" + "Nova pivoted to robotics. " * 20 + "</body></html>"
    run2 = new_run(db_session, kind=RESEARCH_KIND, trigger=RunTrigger.CLI.value)
    await run_research(
        db_session,
        run2,
        router=_router(),
        client=FakeHTTPClient(pages),
        company_ids=[str(company.id)],
        force=True,
    )

    assert db_session.scalar(select(func.count()).select_from(CompanyResearch)) == 1
    versions = db_session.scalars(
        select(CompanyResearchVersion).where(CompanyResearchVersion.company_id == company.id)
    ).all()
    assert len(versions) == 1


async def test_selects_new_and_stale_companies(db_session: Session) -> None:
    fresh = _company(db_session, domain="fresh.ai")
    stale = _company(db_session, domain="stale.ai")
    db_session.add(
        CompanyResearch(
            company_id=fresh.id,
            model="m",
            prompt_version="research_v1",
            generated_at=datetime.now(UTC),
        )
    )
    db_session.add(
        CompanyResearch(
            company_id=stale.id,
            model="m",
            prompt_version="research_v1",
            generated_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
    )
    db_session.flush()

    stats = await _run(db_session)  # no explicit ids -> auto-select
    assert stats["companies_selected"] >= 1
    # fresh company keeps its old research row untouched; stale one is refreshed
    refreshed = db_session.scalar(
        select(CompanyResearch).where(CompanyResearch.company_id == stale.id)
    )
    assert refreshed is not None and refreshed.generated_at.year >= 2026
