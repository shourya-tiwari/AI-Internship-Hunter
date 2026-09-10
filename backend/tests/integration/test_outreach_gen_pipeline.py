"""Integration tests for the outreach-generation stage (offline echo LLM)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.ai.models import LlmCall
from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.outreach.models import OutreachMessage, Resume
from app.domains.research.models import CompanyResearch
from app.domains.settings.service import SettingsService
from app.pipelines.base import new_run
from app.pipelines.models import RunTrigger
from app.pipelines.outreach_gen import OUTREACH_GEN_KIND, regenerate_message, run_outreach_gen


def _company(session: Session, **kw: object) -> Company:
    n = session.scalar(select(func.count()).select_from(Company)) or 0
    defaults: dict[str, object] = {
        "name": "Nimbus AI",
        "slug": f"nimbus-{n}",
        "domain": "nimbus.ai",
        "website": "https://nimbus.ai",
        "ai_domains": ["llm", "rag"],
        "status": "ready",
        "discovery_score": 82,
    }
    defaults.update(kw)
    company = Company(**defaults)
    session.add(company)
    session.flush()
    return company


def _contact(session: Session, company: Company, **kw: object) -> Contact:
    defaults: dict[str, object] = {
        "company_id": company.id,
        "full_name": "Dana Ito",
        "role_title": "Head of Engineering",
        "role_category": "head_engineering",
        "seniority": "director",
        "is_decision_maker": True,
        "email": "dana@nimbus.ai",
        "email_status": "verified",
        "email_source": "public_page",
        "review_status": "ok",
        "discovery_score": 70,
    }
    defaults.update(kw)
    contact = Contact(**defaults)
    session.add(contact)
    session.flush()
    return contact


def _research(session: Session, company: Company) -> CompanyResearch:
    research = CompanyResearch(
        company_id=company.id,
        model="echo:test",
        prompt_version="research_v1",
        overview={
            "what_they_build": "an LLM agent platform",
            "industry": "ai",
            "products": ["Flow"],
        },
        technical={
            "ai_focus": "retrieval agents",
            "technologies": ["python"],
            "stack": ["fastapi"],
        },
        hiring_intel={"internship_openings": ["ML Intern"], "recent_hiring": "growing"},
        business_intel={"funding": "seed", "recent_news": ["raised $4M"]},
        why_this_company={"bullets": ["They ship retrieval agents."]},
    )
    session.add(research)
    session.flush()
    return research


async def _run(
    session: Session, *, company_ids: list[str] | None = None, force: bool = False
) -> dict:
    run = new_run(session, kind=OUTREACH_GEN_KIND, trigger=RunTrigger.CLI.value)
    return await run_outreach_gen(session, run, company_ids=company_ids, force=force)


async def test_generates_full_set_for_a_ready_company(db_session: Session) -> None:
    company = _company(db_session)
    contact = _contact(db_session, company)
    _research(db_session, company)
    db_session.add(Resume(key="llm", label="LLM", storage_path="x", file_name="llm.pdf"))
    db_session.flush()

    stats = await _run(db_session, company_ids=[str(company.id)])

    assert stats["companies_selected"] == 1
    assert stats["messages_generated"] == 4
    msgs = db_session.scalars(
        select(OutreachMessage).where(OutreachMessage.company_id == company.id)
    ).all()
    by_type = {m.type: m for m in msgs}
    assert set(by_type) == {"cold_email", "linkedin_request", "follow_up_1", "follow_up_2"}
    assert all(m.contact_id == contact.id for m in msgs)
    assert all(m.status == "draft" for m in msgs)

    cold = by_type["cold_email"]
    assert cold.channel == "email" and cold.subject and cold.resume_id is not None
    assert by_type["linkedin_request"].channel == "linkedin"
    assert by_type["linkedin_request"].resume_id is None
    assert by_type["follow_up_1"].parent_message_id == cold.id
    assert by_type["follow_up_2"].parent_message_id == cold.id
    for m in msgs:
        assert m.personalization_score is not None
        assert m.generations and m.score_breakdown.get("checks")

    db_session.refresh(company)
    assert company.status == "in_outreach"


async def test_skips_company_without_emailable_decision_maker(db_session: Session) -> None:
    company = _company(db_session)
    _contact(db_session, company, email=None, email_status="guessed")

    stats = await _run(db_session, company_ids=[str(company.id)])
    assert stats["messages_generated"] == 0
    assert db_session.scalar(select(func.count()).select_from(OutreachMessage)) == 0


async def test_low_score_regenerates_once_and_flags_needs_review(db_session: Session) -> None:
    company = _company(db_session)
    _contact(db_session, company)
    _research(db_session, company)
    # echo scorer returns 75; force it under threshold
    SettingsService(db_session).apply({"ai.personalization_threshold": 95})

    stats = await _run(db_session, company_ids=[str(company.id)])

    assert stats["needs_review"] >= 1
    cold = db_session.scalar(select(OutreachMessage).where(OutreachMessage.type == "cold_email"))
    assert cold is not None and cold.needs_review is True
    assert len(cold.generations) == 2
    assert cold.generations[1]["trigger"] == "regenerate"


async def test_rerun_hits_cache_and_costs_nothing(db_session: Session) -> None:
    company = _company(db_session)
    _contact(db_session, company)
    _research(db_session, company)

    await _run(db_session, company_ids=[str(company.id)])
    calls_after_first = db_session.scalar(select(func.count()).select_from(LlmCall))

    stats = await _run(db_session, company_ids=[str(company.id)])
    assert stats["cost_usd"] == 0.0
    assert db_session.scalar(select(func.count()).select_from(LlmCall)) == calls_after_first
    # superseded + fresh draft per type
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(OutreachMessage)
            .where(OutreachMessage.status == "draft")
        )
        == 4
    )


async def test_budget_exceeded_halts_the_batch(db_session: Session) -> None:
    company = _company(db_session)
    _contact(db_session, company)
    SettingsService(db_session).apply({"ai.monthly_budget_usd": 0.000001})
    db_session.add(
        LlmCall(
            purpose="research",
            model="m",
            prompt_version="v1",
            cache_key=f"seed-{uuid.uuid4()}",
            input_tokens=1,
            output_tokens=1,
            cost_usd=1.0,
            status="ok",
        )
    )
    db_session.flush()

    stats = await _run(db_session, company_ids=[str(company.id)])
    assert stats.get("halted") == "budget_exceeded"
    assert stats["messages_generated"] == 0


async def test_regenerate_message_supersedes_prior(db_session: Session) -> None:
    company = _company(db_session)
    _contact(db_session, company)
    _research(db_session, company)
    await _run(db_session, company_ids=[str(company.id)])

    cold = db_session.scalar(select(OutreachMessage).where(OutreachMessage.type == "cold_email"))
    assert cold is not None
    fresh = await regenerate_message(db_session, cold.id, instructions="mention their $4M raise")

    db_session.refresh(cold)
    assert cold.status == "superseded"
    assert fresh.id != cold.id and fresh.status == "draft" and fresh.type == "cold_email"
    active = db_session.scalars(
        select(OutreachMessage).where(
            OutreachMessage.type == "cold_email", OutreachMessage.status == "draft"
        )
    ).all()
    assert len(active) == 1
