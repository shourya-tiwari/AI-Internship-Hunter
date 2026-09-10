"""The research stage: select companies, ground, generate, validate, persist, promote.

Fetching context is async (I/O-bound); persistence reuses the sync session and the
M3 domain services (ADR-020 / ADR-023). Every model call is cache-checked first and
budget-checked before spending (ADR-010).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import uuid
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.events import SENDING_AUTO_PAUSED, DomainEvent, publish
from app.core.http import PoliteClient
from app.core.logging import get_logger
from app.domains.ai.models import LlmCallStatus
from app.domains.ai.service import AiBudgetExceeded, AiLedgerService, RecordedUsage
from app.domains.companies.models import Company
from app.domains.research.schemas import ResearchOutput, Source, WhyCompanyOutput
from app.domains.research.service import ResearchSaveInput, ResearchService
from app.domains.settings.service import SettingsService
from app.integrations.llm.base import LLMError, LLMResult
from app.integrations.llm.prompts import get as get_prompt
from app.integrations.llm.prompts import resolve_version
from app.integrations.llm.router import LLMRouter, build_router
from app.pipelines.base import RunTracker
from app.pipelines.models import PipelineRun
from app.pipelines.research_context import HttpFetcher, ResearchContext, build_context

logger = get_logger(__name__)

RESEARCH_KIND = "research"

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def _cache_key(prompt_version: str, fingerprint: str) -> str:
    return hashlib.sha256(f"{prompt_version}\n{fingerprint}".encode()).hexdigest()


def _extract_json(content: str) -> dict[str, object]:
    text = content.strip()
    fence = _JSON_FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("model output was not a JSON object")
    return parsed


@dataclass(slots=True)
class _OneResult:
    researched: bool = False
    cached: bool = False
    cost_usd: float = 0.0
    tokens: int = 0
    error: str | None = None


def _profile_ai_domains(company: Company) -> str:
    return ", ".join(company.ai_domains) or "not specified"


async def _generate(
    router: LLMRouter,
    *,
    purpose: str,
    prompt_versions: Mapping[str, object],
    company: Company,
    context: ResearchContext,
) -> tuple[ResearchOutput | WhyCompanyOutput, LLMResult, LlmCallStatus, dict[str, object]]:
    """Call the model, validate, and repair once. Raises on unrecoverable output."""
    template = get_prompt(purpose, prompt_versions)
    base_prompt = template.render(
        company_name=company.name,
        ai_domains=_profile_ai_domains(company),
        profile=context.profile_summary,
        context=context.render(),
        repair_note="",
    )
    model_cls: type[ResearchOutput] | type[WhyCompanyOutput] = (
        WhyCompanyOutput if purpose == "why_company" else ResearchOutput
    )

    result = await router.complete_for(purpose, base_prompt, response_schema={"type": "object"})
    total_in = result.usage.input_tokens
    total_out = result.usage.output_tokens
    total_cost = result.usage.cost_usd

    for status in (LlmCallStatus.OK, LlmCallStatus.REPAIRED):
        try:
            parsed = _extract_json(result.content)
            validated = model_cls.model_validate(parsed)
        except (ValueError, ValidationError) as exc:
            if status is LlmCallStatus.REPAIRED:
                raise LLMError(f"{purpose}: output invalid after repair - {exc}") from exc
            repair_prompt = template.render(
                company_name=company.name,
                ai_domains=_profile_ai_domains(company),
                profile=context.profile_summary,
                context=context.render(),
                repair_note=(
                    f"\n\nYour previous answer was rejected: {exc}\n"
                    f"Previous answer:\n{result.content[:2000]}\n"
                    "Return ONLY corrected JSON."
                ),
            )
            result = await router.complete_for(
                purpose, repair_prompt, response_schema={"type": "object"}
            )
            total_in += result.usage.input_tokens
            total_out += result.usage.output_tokens
            total_cost += result.usage.cost_usd
            continue
        else:
            merged = result.model_copy(
                update={
                    "usage": result.usage.model_copy(
                        update={
                            "input_tokens": total_in,
                            "output_tokens": total_out,
                            "cost_usd": round(total_cost, 6),
                        }
                    )
                }
            )
            return validated, merged, status, parsed

    raise LLMError(f"{purpose}: unreachable")  # pragma: no cover


async def _research_one(
    session: Session,
    company: Company,
    *,
    client: HttpFetcher,
    router: LLMRouter,
    ledger: AiLedgerService,
    research_service: ResearchService,
    prompt_versions: Mapping[str, object],
    research_pv: str,
    news_enabled: bool,
) -> _OneResult:
    context = await build_context(session, company, client=client, news_enabled=news_enabled)
    key = _cache_key(research_pv, context.cache_fingerprint())

    cached = ledger.lookup_cache(key)
    if cached is not None and cached.response is not None:
        try:
            cached_output = ResearchOutput.model_validate(cached.response)
        except ValidationError:
            pass
        else:
            research_service.save(
                company,
                ResearchSaveInput(
                    output=cached_output,
                    model=cached.model,
                    prompt_version=cached.prompt_version,
                    tokens_used=(cached.input_tokens or 0) + (cached.output_tokens or 0),
                    cost_usd=0.0,
                    sources=_sources(cached_output, context),
                ),
            )
            return _OneResult(researched=True, cached=True)

    try:
        output, result, status, parsed = await _generate(
            router,
            purpose="research",
            prompt_versions=prompt_versions,
            company=company,
            context=context,
        )
    except LLMError as exc:
        ledger.record(
            purpose="research",
            model="unknown",
            prompt_version=research_pv,
            cache_key=key,
            usage=RecordedUsage(0, 0, 0.0),
            response=None,
            status=LlmCallStatus.FAILED,
            company_id=company.id,
        )
        return _OneResult(error=str(exc))

    assert isinstance(output, ResearchOutput)
    usage = RecordedUsage(
        result.usage.input_tokens, result.usage.output_tokens, result.usage.cost_usd
    )
    ledger.record(
        purpose="research",
        model=result.model,
        prompt_version=research_pv,
        cache_key=key,
        usage=usage,
        response=parsed,
        status=status,
        latency_ms=result.latency_ms,
        company_id=company.id,
    )
    research_service.save(
        company,
        ResearchSaveInput(
            output=output,
            model=result.model,
            prompt_version=research_pv,
            tokens_used=usage.input_tokens + usage.output_tokens,
            cost_usd=usage.cost_usd,
            sources=_sources(output, context),
        ),
    )
    return _OneResult(
        researched=True,
        cached=False,
        cost_usd=usage.cost_usd,
        tokens=usage.input_tokens + usage.output_tokens,
    )


def _sources(output: ResearchOutput, context: ResearchContext) -> list[Source]:
    if output.sources:
        return output.sources
    return [Source(url=s["url"], title=s["title"], used_for=s["kind"]) for s in context.sources]


async def run_research(
    session: Session,
    run: PipelineRun,
    *,
    company_ids: list[str] | None = None,
    force: bool = False,
    router: LLMRouter | None = None,
    client: HttpFetcher | None = None,
) -> dict[str, object]:
    """Execute the research stage for ``run`` (already persisted, status ``running``)."""
    tracker = RunTracker(session, run)
    settings_map = SettingsService(session).get_effective_map()
    prompt_versions = dict(settings_map.get("ai.prompt_versions", {}) or {})
    research_pv = resolve_version("research", prompt_versions)
    stale_days = int(settings_map.get("ai.research_stale_days", 30))
    limit = int(settings_map.get("ai.research_batch_limit", 25))
    news_enabled = bool(settings_map.get("ai.news_lookup_enabled", True))

    research_service = ResearchService(session)
    ledger = AiLedgerService(session)

    only_ids = [uuid.UUID(c) for c in company_ids] if company_ids else None
    targets = research_service.select_targets(
        stale_days=stale_days, prompt_version=research_pv, limit=limit, only_ids=only_ids
    )
    if only_ids is not None and not force:
        targets = [
            c
            for c in targets
            if not research_service.is_fresh(
                c.id, stale_days=stale_days, prompt_version=research_pv
            )
        ]

    if router is None:
        router = build_router(settings_map)

    totals: Counter[str] = Counter()
    totals["selected"] = len(targets)
    halted: str | None = None
    cost_usd = 0.0

    owns_client = client is None
    client = client or PoliteClient()
    try:
        for company in targets:
            tracker.ensure_not_cancelled()
            try:
                ledger.check_budget()
            except AiBudgetExceeded as exc:
                halted = "budget_exceeded"
                status = ledger.budget_status()
                logger.warning(
                    "sending_auto_paused_like",
                    reason="ai_budget_exceeded",
                    month=status.month,
                    spent_usd=status.spent_usd,
                    budget_usd=status.budget_usd,
                    detail=str(exc),
                )
                publish(
                    DomainEvent(
                        name=SENDING_AUTO_PAUSED,
                        title="Research paused — AI budget exceeded",
                        summary=f"${status.spent_usd:.2f} spent of ${status.budget_usd:.2f} "
                        f"({status.month})",
                        entity_type=None,
                        payload={
                            "reason": "ai_budget_exceeded",
                            "stage": "research",
                            "month": status.month,
                            "spent_usd": status.spent_usd,
                            "budget_usd": status.budget_usd,
                            "dedup": f"ai_budget_exceeded:{status.month}",
                        },
                    ),
                    session,
                )
                break

            with tracker.stage(f"company:{company.slug}") as outcome:
                res = await _research_one(
                    session,
                    company,
                    client=client,
                    router=router,
                    ledger=ledger,
                    research_service=research_service,
                    prompt_versions=prompt_versions,
                    research_pv=research_pv,
                    news_enabled=news_enabled,
                )
                if res.error:
                    outcome.errors.append(res.error)
                    totals["failed"] += 1
                elif res.cached:
                    totals["cached"] += 1
                    totals["researched"] += 1
                else:
                    totals["researched"] += 1
                cost_usd += res.cost_usd
                outcome.stats.update({"cached": int(res.cached), "tokens": res.tokens})
    finally:
        if owns_client:
            await client.aclose()

    budget = ledger.budget_status()
    stats: dict[str, object] = {
        "companies_selected": totals["selected"],
        "researched": totals["researched"],
        "cached": totals["cached"],
        "failed": totals["failed"],
        "cost_usd": round(cost_usd, 6),
        "month_to_date_usd": budget.spent_usd,
        "budget_remaining_usd": budget.remaining_usd,
    }
    if halted:
        stats["halted"] = halted
    next_stages = ["contact-discovery"] if totals["researched"] and not halted else []
    tracker.finalize(stats, next_stages=next_stages)
    return stats


async def regenerate_why_this_company(
    session: Session,
    company_id: uuid.UUID,
    *,
    router: LLMRouter | None = None,
    client: HttpFetcher | None = None,
) -> WhyCompanyOutput:
    """Cheap targeted refresh of just the "Why This Company" bullets."""
    company = session.get(Company, company_id)
    if company is None:
        raise ValueError(f"no company {company_id}")
    settings_map = SettingsService(session).get_effective_map()
    prompt_versions = dict(settings_map.get("ai.prompt_versions", {}) or {})
    router = router or build_router(settings_map)

    owns_client = client is None
    client = client or PoliteClient()
    try:
        context = await build_context(session, company, client=client, news_enabled=False)
    finally:
        if owns_client:
            await client.aclose()

    output, _result, _status, _parsed = await _generate(
        router,
        purpose="why_company",
        prompt_versions=prompt_versions,
        company=company,
        context=context,
    )
    assert isinstance(output, WhyCompanyOutput)
    ResearchService(session).set_why_this_company(company_id, output.bullets)
    return output


def run_research_sync(
    session: Session,
    run: PipelineRun,
    *,
    company_ids: list[str] | None = None,
    force: bool = False,
) -> dict[str, object]:
    """Blocking wrapper for the CLI and Celery."""
    return asyncio.run(run_research(session, run, company_ids=company_ids, force=force))
