"""The outreach-generation stage (M5, ADR-027).

For every ``ready`` company that has an emailable decision-maker contact, generate
a cold email, a LinkedIn connection request, and two follow-ups; score each for
personalization (LLM-as-judge); regenerate a sub-threshold draft **once** with the
failed checks fed back; attach the best-matching resume (deterministic, no AI);
and persist through ``OutreachService``.

Reuses the M3 LLM machinery exactly - ``LLMRouter`` (routing + fallback + offline
echo), the ``llm_calls`` response cache + cost ledger, the monthly budget guard,
and versioned prompts. Sending is **not** implemented here (M6).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import uuid
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.events import (
    OUTREACH_GENERATED,
    SENDING_AUTO_PAUSED,
    DomainEvent,
    publish,
)
from app.core.http import PoliteClient
from app.core.logging import get_logger
from app.domains.ai.models import LlmCallStatus
from app.domains.ai.service import AiBudgetExceeded, AiLedgerService, RecordedUsage
from app.domains.companies.enums import CompanyStatus
from app.domains.companies.models import Company
from app.domains.contacts.enums import EMAILABLE_STATUSES
from app.domains.contacts.models import Contact
from app.domains.jobs.models import Job
from app.domains.outreach.enums import (
    GENERATED_TYPES,
    PROMPT_PURPOSE_FOR_TYPE,
    RESUME_KEYS,
    MessageStatus,
    OutreachType,
)
from app.domains.outreach.matcher import match_resume_key
from app.domains.outreach.models import OutreachMessage
from app.domains.outreach.schemas import OutreachDraft, PersonalizationScore
from app.domains.outreach.service import GenerationInput, OutreachService
from app.domains.research.models import CompanyResearch
from app.domains.settings.service import SettingsService
from app.integrations.llm.base import LLMError, LLMResult
from app.integrations.llm.prompts import get as get_prompt
from app.integrations.llm.prompts import resolve_version
from app.integrations.llm.router import LLMRouter, build_router
from app.pipelines.base import RunTracker
from app.pipelines.models import PipelineRun
from app.pipelines.research_context import HttpFetcher, profile_summary

logger = get_logger(__name__)

OUTREACH_GEN_KIND = "outreach_gen"

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)
_FOLLOWUP_NUMBER = {OutreachType.FOLLOW_UP_1: 1, OutreachType.FOLLOW_UP_2: 2}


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


# --------------------------------------------------------------------------- #
# grounding (sync)                                                            #
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class _Target:
    company: Company
    contact: Contact
    research_text: str
    job_title: str | None
    stack: list[str]
    ai_domains: list[str]


def _render_research(research: CompanyResearch | None) -> str:
    if research is None:
        return "(no research on file - keep claims generic and lower confidence)"
    ov = research.overview or {}
    tech = research.technical or {}
    hiring = research.hiring_intel or {}
    biz = research.business_intel or {}
    why = (research.why_this_company or {}).get("bullets", [])
    stack = ", ".join([*tech.get("technologies", []), *tech.get("stack", [])]) or "n/a"
    internships = ", ".join(hiring.get("internship_openings", []) or []) or "none noted"
    news = ", ".join(str(n) for n in (biz.get("recent_news", []) or [])) or "n/a"
    lines = [
        f"What they build: {ov.get('what_they_build', 'n/a')}",
        f"Industry: {ov.get('industry', 'n/a')}",
        f"Products: {', '.join(ov.get('products', []) or []) or 'n/a'}",
        f"AI focus: {tech.get('ai_focus', 'n/a')}",
        f"Tech / stack: {stack}",
        f"Hiring signals: {hiring.get('recent_hiring', 'n/a')}; internships: {internships}",
        f"Business: funding {biz.get('funding', 'n/a')}; news {news}",
    ]
    if why:
        lines.append("Why this company: " + " | ".join(str(b) for b in why))
    return "\n".join(lines)


def _plan_targets(
    session: Session, *, only_company_ids: list[uuid.UUID] | None, force: bool, limit: int
) -> list[_Target]:
    stmt = select(Company).where(Company.deleted_at.is_(None))
    if only_company_ids is not None:
        stmt = stmt.where(Company.id.in_(only_company_ids))
    else:
        statuses = [CompanyStatus.READY]
        if force:
            statuses += [CompanyStatus.IN_OUTREACH, CompanyStatus.ENGAGED]
        stmt = stmt.where(Company.status.in_(statuses))
    stmt = stmt.order_by(Company.discovery_score.desc().nullslast(), Company.created_at).limit(
        limit
    )

    emailable = [s.value for s in EMAILABLE_STATUSES]
    targets: list[_Target] = []
    for company in session.scalars(stmt).all():
        contact = session.scalars(
            select(Contact)
            .where(
                Contact.company_id == company.id,
                Contact.deleted_at.is_(None),
                Contact.is_decision_maker.is_(True),
                Contact.email.is_not(None),
                Contact.email_status.in_(emailable),
                Contact.review_status.in_(("ok", "cleared")),
            )
            .order_by(Contact.discovery_score.desc().nullslast(), Contact.created_at)
            .limit(1)
        ).first()
        if contact is None:
            continue
        research = session.scalar(
            select(CompanyResearch).where(CompanyResearch.company_id == company.id)
        )
        job = session.scalars(
            select(Job)
            .where(Job.company_id == company.id, Job.status != "closed")
            .order_by(Job.is_internship.desc(), Job.posted_at.desc().nullslast())
            .limit(1)
        ).first()
        stack = []
        if research is not None:
            tech = research.technical or {}
            stack = [*tech.get("technologies", []), *tech.get("stack", [])]
        targets.append(
            _Target(
                company=company,
                contact=contact,
                research_text=_render_research(research),
                job_title=job.title if job else None,
                stack=[str(s) for s in stack],
                ai_domains=list(company.ai_domains or []),
            )
        )
    return targets


# --------------------------------------------------------------------------- #
# generation + scoring (async)                                                #
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class _Drafted:
    msg_type: OutreachType
    draft: OutreachDraft
    score: PersonalizationScore
    model: str
    prompt_version: str
    generations: list[dict[str, object]]
    needs_review: bool
    cost_usd: float = 0.0
    tokens: int = 0
    cached: bool = False


@dataclass(slots=True)
class _CompanyResult:
    created: int = 0
    needs_review: int = 0
    cost_usd: float = 0.0
    errors: list[str] = field(default_factory=list)


async def _complete_json(
    router: LLMRouter,
    *,
    purpose: str,
    render_vars: dict[str, str],
    template_version: str,
) -> tuple[dict[str, object], LLMResult, LlmCallStatus]:
    """Call the model for ``purpose`` and JSON-parse it, with one repair retry."""
    template = get_prompt(purpose)
    prompt = template.render(repair_note="", **render_vars)
    result = await router.complete_for(purpose, prompt, response_schema={"type": "object"})
    total_in, total_out, total_cost = (
        result.usage.input_tokens,
        result.usage.output_tokens,
        result.usage.cost_usd,
    )
    for status in (LlmCallStatus.OK, LlmCallStatus.REPAIRED):
        try:
            parsed = _extract_json(result.content)
        except ValueError as exc:
            if status is LlmCallStatus.REPAIRED:
                raise LLMError(f"{purpose}: invalid JSON after repair - {exc}") from exc
            repair = template.render(
                repair_note=(
                    f"\n\nYour previous answer was rejected: {exc}\n"
                    f"Previous answer:\n{result.content[:1500]}\nReturn ONLY corrected JSON."
                ),
                **render_vars,
            )
            result = await router.complete_for(purpose, repair, response_schema={"type": "object"})
            total_in += result.usage.input_tokens
            total_out += result.usage.output_tokens
            total_cost += result.usage.cost_usd
        else:
            merged = _merge_usage(result, total_in, total_out, total_cost)
            return parsed, merged, status
    raise LLMError(f"{purpose}: unreachable")  # pragma: no cover


def _merge_usage(result: LLMResult, in_: int, out: int, cost: float) -> LLMResult:
    return result.model_copy(
        update={
            "usage": result.usage.model_copy(
                update={"input_tokens": in_, "output_tokens": out, "cost_usd": round(cost, 6)}
            )
        }
    )


def _score_render_vars(target: _Target, draft: OutreachDraft) -> dict[str, str]:
    return {
        "company_name": target.company.name,
        "recipient_role": target.contact.role_title or target.contact.role_category.value,
        "research": target.research_text,
        "subject": draft.subject or "(none)",
        "body": draft.body,
    }


class _Generator:
    def __init__(
        self,
        session: Session,
        *,
        router: LLMRouter,
        ledger: AiLedgerService,
        prompt_versions: Mapping[str, object],
        threshold: int,
        regenerate: bool,
        instructions: str | None = None,
        salt: str = "",
    ) -> None:
        self._session = session
        self._router = router
        self._ledger = ledger
        self._pv = prompt_versions
        self._threshold = threshold
        self._regenerate = regenerate
        self._instructions = instructions
        #: distinguishes an explicit manual regeneration from the batch cache.
        self._salt = salt

    async def draft(
        self, target: _Target, msg_type: OutreachType, *, previous_body: str | None
    ) -> _Drafted:
        purpose = PROMPT_PURPOSE_FOR_TYPE[msg_type]
        gen_pv = resolve_version(purpose, self._pv)
        score_pv = resolve_version("personalization_score", self._pv)
        render_vars = self._render_vars(target, msg_type, previous_body)

        key = _cache_key(gen_pv, self._fingerprint(target, msg_type, previous_body))
        draft, cost, tokens, model, cached = await self._generate_or_cache(
            purpose, gen_pv, key, render_vars, target.company.id
        )

        score, s_cost, s_tokens, _ = await self._score(target, draft, score_pv)
        cost += s_cost
        tokens += s_tokens
        generations: list[dict[str, object]] = [
            _generation_entry(1, "generate", draft, score, model)
        ]

        if self._regenerate and score.score < self._threshold:
            better_draft, better_score, r_cost, r_tokens, r_model = await self._regenerate_once(
                target, msg_type, previous_body, draft, score, score_pv
            )
            cost += r_cost
            tokens += r_tokens
            generations.append(
                _generation_entry(2, "regenerate", better_draft, better_score, r_model)
            )
            if better_score.score >= score.score:
                draft, score, model = better_draft, better_score, r_model

        return _Drafted(
            msg_type=msg_type,
            draft=draft,
            score=score,
            model=model,
            prompt_version=gen_pv,
            generations=generations,
            needs_review=score.score < self._threshold,
            cost_usd=round(cost, 6),
            tokens=tokens,
            cached=cached,
        )

    async def _generate_or_cache(
        self,
        purpose: str,
        gen_pv: str,
        key: str,
        render_vars: dict[str, str],
        company_id: uuid.UUID,
    ) -> tuple[OutreachDraft, float, int, str, bool]:
        cached = self._ledger.lookup_cache(key)
        if cached is not None and cached.response is not None and self._instructions is None:
            try:
                return OutreachDraft.model_validate(cached.response), 0.0, 0, cached.model, True
            except ValidationError:
                pass
        parsed, result, status = await _complete_json(
            self._router, purpose=purpose, render_vars=render_vars, template_version=gen_pv
        )
        draft = OutreachDraft.model_validate(parsed)
        self._ledger.record(
            purpose=purpose,
            model=result.model,
            prompt_version=gen_pv,
            cache_key=key,
            usage=RecordedUsage(
                result.usage.input_tokens, result.usage.output_tokens, result.usage.cost_usd
            ),
            response=parsed,
            status=status,
            latency_ms=result.latency_ms,
            company_id=company_id,
        )
        return (
            draft,
            result.usage.cost_usd,
            result.usage.total_tokens,
            result.model,
            False,
        )

    async def _score(
        self, target: _Target, draft: OutreachDraft, score_pv: str
    ) -> tuple[PersonalizationScore, float, int, str]:
        key = _cache_key(
            score_pv,
            _stable_json(
                {
                    "company": target.company.name.lower(),
                    "role": (target.contact.role_title or "").lower(),
                    "subject": (draft.subject or "").strip().lower(),
                    "body": draft.body.strip().lower(),
                    "research": target.research_text,
                }
            ),
        )
        cached = self._ledger.lookup_cache(key)
        if cached is not None and cached.response is not None:
            try:
                return PersonalizationScore.model_validate(cached.response), 0.0, 0, cached.model
            except ValidationError:
                pass
        parsed, result, status = await _complete_json(
            self._router,
            purpose="personalization_score",
            render_vars=_score_render_vars(target, draft),
            template_version=score_pv,
        )
        score = PersonalizationScore.model_validate(parsed)
        self._ledger.record(
            purpose="personalization_score",
            model=result.model,
            prompt_version=score_pv,
            cache_key=key,
            usage=RecordedUsage(
                result.usage.input_tokens, result.usage.output_tokens, result.usage.cost_usd
            ),
            response=parsed,
            status=status,
            latency_ms=result.latency_ms,
            company_id=target.company.id,
        )
        return score, result.usage.cost_usd, result.usage.total_tokens, result.model

    async def _regenerate_once(
        self,
        target: _Target,
        msg_type: OutreachType,
        previous_body: str | None,
        prev_draft: OutreachDraft,
        prev_score: PersonalizationScore,
        score_pv: str,
    ) -> tuple[OutreachDraft, PersonalizationScore, float, int, str]:
        purpose = PROMPT_PURPOSE_FOR_TYPE[msg_type]
        template = get_prompt(purpose)
        failed = ", ".join(prev_score.failed_labels()) or "be more specific"
        note = (
            f"\n\nThe previous draft scored {prev_score.score}/100. Failed checks: {failed}. "
            f"Rewrite so those checks pass. Previous draft:\n{prev_draft.body[:1200]}"
        )
        if self._instructions:
            note += f"\nOperator instructions: {self._instructions}"
        prompt = template.render(
            repair_note=note, **self._render_vars(target, msg_type, previous_body)
        )
        result = await self._router.complete_for(
            purpose, prompt, response_schema={"type": "object"}
        )
        gen_pv = resolve_version(purpose, self._pv)
        regen_key = _cache_key(
            gen_pv, self._fingerprint(target, msg_type, previous_body) + "|regen"
        )
        try:
            parsed = _extract_json(result.content)
            draft = OutreachDraft.model_validate(parsed)
        except (ValueError, ValidationError):
            return (
                prev_draft,
                prev_score,
                result.usage.cost_usd,
                result.usage.total_tokens,
                result.model,
            )
        self._ledger.record(
            purpose=purpose,
            model=result.model,
            prompt_version=gen_pv,
            cache_key=regen_key,
            usage=RecordedUsage(
                result.usage.input_tokens, result.usage.output_tokens, result.usage.cost_usd
            ),
            response=parsed,
            status=LlmCallStatus.REPAIRED,
            latency_ms=result.latency_ms,
            company_id=target.company.id,
        )
        score, s_cost, s_tokens, _ = await self._score(target, draft, score_pv)
        return (
            draft,
            score,
            result.usage.cost_usd + s_cost,
            result.usage.total_tokens + s_tokens,
            result.model,
        )

    def _render_vars(
        self, target: _Target, msg_type: OutreachType, previous_body: str | None
    ) -> dict[str, str]:
        return {
            "company_name": target.company.name,
            "recipient_name": target.contact.full_name,
            "recipient_role": target.contact.role_title or target.contact.role_category.value,
            "profile": profile_summary(self._session),
            "projects": _projects_summary(self._session),
            "research": target.research_text,
            "previous_message": previous_body or "(none)",
            "followup_number": str(_FOLLOWUP_NUMBER.get(msg_type, 1)),
        }

    def _fingerprint(
        self, target: _Target, msg_type: OutreachType, previous_body: str | None
    ) -> str:
        return _stable_json(
            {
                "type": msg_type.value,
                "company": target.company.name.lower(),
                "domain": (target.company.domain or "").lower(),
                "ai_domains": sorted(target.ai_domains),
                "role": (target.contact.role_title or target.contact.role_category.value).lower(),
                "seniority": target.contact.seniority,
                "research": target.research_text,
                "profile": profile_summary(self._session),
                "previous": (previous_body or "").strip(),
                "salt": self._salt,
                "instructions": self._instructions or "",
            }
        )


def _projects_summary(session: Session) -> str:
    from app.domains.profile.repository import ProfileRepository

    profile = ProfileRepository(session).get()
    if profile is None or not profile.projects:
        return "(no projects listed)"
    bits = []
    for proj in profile.projects[:5]:
        name = proj.get("name") or proj.get("title") or ""
        desc = proj.get("description") or proj.get("summary") or ""
        if name or desc:
            bits.append(f"{name}: {desc}".strip(": "))
    return " | ".join(bits) or "(no projects listed)"


def _stable_json(payload: dict[str, object]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _generation_entry(
    attempt: int,
    trigger: str,
    draft: OutreachDraft,
    score: PersonalizationScore,
    model: str,
) -> dict[str, object]:
    return {
        "attempt": attempt,
        "trigger": trigger,
        "model": model,
        "subject": draft.subject,
        "body": draft.body,
        "score": score.score,
        "checks": [c.model_dump() for c in score.checks],
        "failed": score.failed_labels(),
        "notes": score.notes,
    }


# --------------------------------------------------------------------------- #
# stage entrypoint                                                            #
# --------------------------------------------------------------------------- #


def _available_resume_keys(session: Session) -> set[str]:
    from app.domains.outreach.models import Resume

    keys = set(session.scalars(select(Resume.key)).all())
    return {k for k in keys if k in RESUME_KEYS}


def _default_resume_key(session: Session) -> str | None:
    from app.domains.outreach.models import Resume

    return session.scalar(select(Resume.key).where(Resume.is_default.is_(True)))


async def run_outreach_gen(
    session: Session,
    run: PipelineRun,
    *,
    company_ids: list[str] | None = None,
    force: bool = False,
    router: LLMRouter | None = None,
    client: HttpFetcher | None = None,
) -> dict[str, object]:
    tracker = RunTracker(session, run)
    settings_map = SettingsService(session).get_effective_map()
    prompt_versions = dict(settings_map.get("ai.prompt_versions", {}) or {})
    limit = int(settings_map.get("outreach.batch_limit", 15))
    threshold = int(settings_map.get("ai.personalization_threshold", 70))
    regenerate = bool(settings_map.get("outreach.regenerate_on_low_score", True))
    enabled_types = {
        OutreachType(t)
        for t in settings_map.get("outreach.enabled_types", [t.value for t in GENERATED_TYPES])
        if t in {x.value for x in GENERATED_TYPES}
    }

    only_ids = [uuid.UUID(c) for c in company_ids] if company_ids else None
    targets = _plan_targets(session, only_company_ids=only_ids, force=force, limit=limit)

    if router is None:
        router = build_router(settings_map)
    ledger = AiLedgerService(session)
    service = OutreachService(session)
    available_keys = _available_resume_keys(session)
    default_key = _default_resume_key(session)
    generator = _Generator(
        session,
        router=router,
        ledger=ledger,
        prompt_versions=prompt_versions,
        threshold=threshold,
        regenerate=regenerate,
    )

    totals: Counter[str] = Counter()
    totals["companies_selected"] = len(targets)
    total_cost = 0.0
    halted: str | None = None

    owns_client = client is None
    client = client or PoliteClient()
    try:
        for target in targets:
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
                        title="Outreach generation paused — AI budget exceeded",
                        summary=f"${status.spent_usd:.2f} spent of ${status.budget_usd:.2f} "
                        f"({status.month})",
                        entity_type=None,
                        payload={
                            "reason": "ai_budget_exceeded",
                            "month": status.month,
                            "spent_usd": status.spent_usd,
                            "budget_usd": status.budget_usd,
                            "dedup": f"ai_budget_exceeded:{status.month}",
                        },
                    ),
                    session,
                )
                break

            with tracker.stage(f"company:{target.company.slug}") as outcome:
                result = await _generate_for_company(
                    session,
                    service,
                    generator,
                    target,
                    enabled_types=enabled_types,
                    available_keys=available_keys,
                    default_key=default_key,
                )
                totals["messages_generated"] += result.created
                totals["needs_review"] += result.needs_review
                total_cost += result.cost_usd
                for err in result.errors:
                    outcome.errors.append(err)
                if result.created and target.company.status == CompanyStatus.READY:
                    target.company.status = CompanyStatus.IN_OUTREACH
                    session.flush()
                if result.created:
                    publish(
                        DomainEvent(
                            name=OUTREACH_GENERATED,
                            title=f"Outreach drafted for {target.company.name}",
                            summary=f"{result.created} message(s), "
                            f"{result.needs_review} need review",
                            entity_type="company",
                            entity_id=str(target.company.id),
                            payload={
                                "company": target.company.name,
                                "messages": result.created,
                                "needs_review": result.needs_review,
                                "dedup": f"outreach_gen:{run.id}:{target.company.id}",
                            },
                        ),
                        session,
                    )
                outcome.stats.update(
                    {"messages": result.created, "needs_review": result.needs_review}
                )
    finally:
        if owns_client:
            await client.aclose()

    budget = ledger.budget_status()
    stats: dict[str, object] = {
        "companies_selected": totals["companies_selected"],
        "messages_generated": totals["messages_generated"],
        "needs_review": totals["needs_review"],
        "cost_usd": round(total_cost, 6),
        "month_to_date_usd": budget.spent_usd,
        "budget_remaining_usd": budget.remaining_usd,
    }
    if halted:
        stats["halted"] = halted
    tracker.finalize(stats)
    return stats


async def _generate_for_company(
    session: Session,
    service: OutreachService,
    generator: _Generator,
    target: _Target,
    *,
    enabled_types: set[OutreachType],
    available_keys: set[str],
    default_key: str | None,
) -> _CompanyResult:
    result = _CompanyResult()
    resume_key = match_resume_key(
        available_keys=available_keys,
        ai_domains=target.ai_domains,
        stack=target.stack,
        job_title=target.job_title,
        default_key=default_key,
    )
    resume_id = _resume_id_for_key(session, resume_key)

    cold_body: str | None = None
    cold_id: uuid.UUID | None = None
    order = [
        OutreachType.COLD_EMAIL,
        OutreachType.LINKEDIN_REQUEST,
        OutreachType.FOLLOW_UP_1,
        OutreachType.FOLLOW_UP_2,
    ]
    for msg_type in order:
        if msg_type not in enabled_types:
            continue
        needs_previous = msg_type in _FOLLOWUP_NUMBER
        if needs_previous and cold_body is None:
            continue
        try:
            drafted = await generator.draft(
                target, msg_type, previous_body=cold_body if needs_previous else None
            )
        except LLMError as exc:
            result.errors.append(f"{msg_type.value}: {exc}")
            continue

        parent = cold_id if needs_previous else None
        message = service.save_generation(
            GenerationInput(
                company_id=target.company.id,
                contact_id=target.contact.id,
                msg_type=msg_type,
                draft=drafted.draft,
                score=drafted.score,
                model=drafted.model,
                prompt_version=drafted.prompt_version,
                resume_id=resume_id if msg_type != OutreachType.LINKEDIN_REQUEST else None,
                parent_message_id=parent,
                generations=drafted.generations,
                needs_review=drafted.needs_review,
            )
        )
        result.created += 1
        result.cost_usd += drafted.cost_usd
        result.needs_review += int(drafted.needs_review)
        if msg_type is OutreachType.COLD_EMAIL:
            cold_body = drafted.draft.body
            cold_id = message.id
    return result


def _resume_id_for_key(session: Session, key: str | None) -> uuid.UUID | None:
    if key is None:
        return None
    from app.domains.outreach.models import Resume

    return session.scalar(select(Resume.id).where(Resume.key == key))


# --------------------------------------------------------------------------- #
# single-message regeneration (POST /outreach/{id}/regenerate)                #
# --------------------------------------------------------------------------- #


async def regenerate_message(
    session: Session,
    message_id: uuid.UUID,
    *,
    instructions: str | None = None,
    router: LLMRouter | None = None,
) -> OutreachMessage:
    """Regenerate one draft: supersede it and write a fresh, re-scored draft."""
    message = session.get(OutreachMessage, message_id)
    if message is None:
        raise ValueError(f"no outreach message {message_id}")
    if message.status not in (MessageStatus.DRAFT.value, MessageStatus.APPROVED.value):
        raise ValueError(f"a {message.status} message cannot be regenerated")

    company = session.get(Company, message.company_id)
    contact = session.get(Contact, message.contact_id) if message.contact_id else None
    if company is None or contact is None:
        raise ValueError("message is missing its company or contact")

    settings_map = SettingsService(session).get_effective_map()
    prompt_versions = dict(settings_map.get("ai.prompt_versions", {}) or {})
    threshold = int(settings_map.get("ai.personalization_threshold", 70))
    research = session.scalar(
        select(CompanyResearch).where(CompanyResearch.company_id == company.id)
    )
    tech = (research.technical or {}) if research else {}
    target = _Target(
        company=company,
        contact=contact,
        research_text=_render_research(research),
        job_title=None,
        stack=[str(s) for s in [*tech.get("technologies", []), *tech.get("stack", [])]],
        ai_domains=list(company.ai_domains or []),
    )
    msg_type = OutreachType(message.type)
    previous_body = None
    if msg_type in _FOLLOWUP_NUMBER and message.parent_message_id:
        parent = session.get(OutreachMessage, message.parent_message_id)
        previous_body = parent.body if parent else None

    generator = _Generator(
        session,
        router=router or build_router(settings_map),
        ledger=AiLedgerService(session),
        prompt_versions=prompt_versions,
        threshold=threshold,
        regenerate=True,
        instructions=instructions,
        salt=str(message_id),
    )
    drafted = await generator.draft(target, msg_type, previous_body=previous_body)
    return OutreachService(session).save_generation(
        GenerationInput(
            company_id=company.id,
            contact_id=contact.id,
            msg_type=msg_type,
            draft=drafted.draft,
            score=drafted.score,
            model=drafted.model,
            prompt_version=drafted.prompt_version,
            resume_id=message.resume_id,
            parent_message_id=message.parent_message_id,
            generations=drafted.generations,
            needs_review=drafted.needs_review,
        )
    )


# --------------------------------------------------------------------------- #
# follow-ups + reply drafts (M8)                                              #
# --------------------------------------------------------------------------- #


def _target_for(session: Session, company: Company, contact: Contact) -> _Target:
    research = session.scalar(
        select(CompanyResearch).where(CompanyResearch.company_id == company.id)
    )
    tech = (research.technical or {}) if research else {}
    return _Target(
        company=company,
        contact=contact,
        research_text=_render_research(research),
        job_title=None,
        stack=[str(s) for s in [*tech.get("technologies", []), *tech.get("stack", [])]],
        ai_domains=list(company.ai_domains or []),
    )


async def generate_followup(
    session: Session,
    cold_message_id: uuid.UUID,
    followup_number: int,
    *,
    router: LLMRouter | None = None,
) -> OutreachMessage:
    """Generate ``follow_up_{n}`` from the cold email (used when M5 didn't pre-make it)."""
    cold = session.get(OutreachMessage, cold_message_id)
    if cold is None:
        raise ValueError(f"no cold message {cold_message_id}")
    company = session.get(Company, cold.company_id)
    contact = session.get(Contact, cold.contact_id) if cold.contact_id else None
    if company is None or contact is None:
        raise ValueError("cold message is missing its company or contact")

    settings_map = SettingsService(session).get_effective_map()
    msg_type = OutreachType.FOLLOW_UP_1 if followup_number == 1 else OutreachType.FOLLOW_UP_2
    generator = _Generator(
        session,
        router=router or build_router(settings_map),
        ledger=AiLedgerService(session),
        prompt_versions=dict(settings_map.get("ai.prompt_versions", {}) or {}),
        threshold=int(settings_map.get("ai.personalization_threshold", 70)),
        regenerate=bool(settings_map.get("outreach.regenerate_on_low_score", True)),
    )
    drafted = await generator.draft(
        _target_for(session, company, contact), msg_type, previous_body=cold.body
    )
    return OutreachService(session).save_generation(
        GenerationInput(
            company_id=company.id,
            contact_id=contact.id,
            msg_type=msg_type,
            draft=drafted.draft,
            score=drafted.score,
            model=drafted.model,
            prompt_version=drafted.prompt_version,
            resume_id=cold.resume_id,
            parent_message_id=cold.id,
            generations=drafted.generations,
            needs_review=drafted.needs_review,
        )
    )


async def generate_reply_draft(
    session: Session, thread_id: uuid.UUID, *, router: LLMRouter | None = None
) -> OutreachMessage | None:
    """Draft a contextual response to a genuine inbound reply (manual-send only)."""
    from app.domains.threads.models import InboundMessage, Thread

    thread = session.get(Thread, thread_id)
    if thread is None or thread.contact_id is None:
        return None
    company = session.get(Company, thread.company_id)
    contact = session.get(Contact, thread.contact_id)
    if company is None or contact is None:
        return None

    inbound = session.scalars(
        select(InboundMessage)
        .where(InboundMessage.thread_id == thread_id)
        .order_by(InboundMessage.received_at)
    ).all()
    cold = session.scalars(
        select(OutreachMessage)
        .where(
            OutreachMessage.company_id == company.id,
            OutreachMessage.contact_id == contact.id,
            OutreachMessage.type == OutreachType.COLD_EMAIL.value,
        )
        .order_by(OutreachMessage.created_at)
    ).first()
    lines = []
    if cold is not None:
        lines.append(f"[candidate → {contact.full_name}] {cold.body[:600]}")
    for m in inbound:
        lines.append(f"[{contact.full_name} → candidate] {(m.body or m.snippet or '')[:800]}")
    thread_text = "\n\n".join(lines) or "(no thread text available)"

    settings_map = SettingsService(session).get_effective_map()
    target = _target_for(session, company, contact)
    template = get_prompt("reply_draft", dict(settings_map.get("ai.prompt_versions", {}) or {}))
    prompt = template.render(
        repair_note="",
        company_name=company.name,
        recipient_name=contact.full_name,
        recipient_role=contact.role_title or str(contact.role_category),
        profile=profile_summary(session),
        thread=thread_text,
        research=target.research_text,
    )
    router = router or build_router(settings_map)
    result = await router.complete_for("reply_draft", prompt, response_schema={"type": "object"})
    try:
        draft = OutreachDraft.model_validate(_extract_json(result.content))
    except (ValueError, ValidationError) as exc:
        logger.warning("reply_draft_invalid", thread_id=str(thread_id), error=str(exc))
        return None

    pv = resolve_version("reply_draft", dict(settings_map.get("ai.prompt_versions", {}) or {}))
    AiLedgerService(session).record(
        purpose="reply_draft",
        model=result.model,
        prompt_version=pv,
        cache_key=_cache_key(pv, _stable_json({"thread": thread_text, "id": str(thread_id)})),
        usage=RecordedUsage(
            result.usage.input_tokens, result.usage.output_tokens, result.usage.cost_usd
        ),
        response=None,
        status=LlmCallStatus.OK,
        company_id=company.id,
    )
    return OutreachService(session).save_generation(
        GenerationInput(
            company_id=company.id,
            contact_id=contact.id,
            msg_type=OutreachType.REPLY_DRAFT,
            draft=draft,
            score=PersonalizationScore(),
            model=result.model,
            prompt_version=pv,
            resume_id=None,
            parent_message_id=cold.id if cold else None,
            generations=[],
            needs_review=False,
        )
    )


# --------------------------------------------------------------------------- #
# blocking wrappers (CLI / Celery)                                            #
# --------------------------------------------------------------------------- #


def run_outreach_gen_sync(
    session: Session,
    run: PipelineRun,
    *,
    company_ids: list[str] | None = None,
    force: bool = False,
) -> dict[str, object]:
    return asyncio.run(run_outreach_gen(session, run, company_ids=company_ids, force=force))


def regenerate_message_sync(
    session: Session, message_id: uuid.UUID, *, instructions: str | None = None
) -> OutreachMessage:
    return asyncio.run(regenerate_message(session, message_id, instructions=instructions))
