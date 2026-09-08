"""Company research use-cases: read current / history, persist + version + promote.

The LLM orchestration and grounding live in ``app.pipelines.research``; this
service is the transaction boundary for writing research: it archives the previous
row, writes the new one, and promotes hot facts onto ``companies`` (DATABASE.md
section 3).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.domains.companies.enums import AI_DOMAINS, CompanyStatus
from app.domains.companies.models import Company
from app.domains.research.models import CompanyResearch
from app.domains.research.repository import CompanyResearchRepository
from app.domains.research.schemas import (
    CompanyResearchRead,
    CompanyResearchVersionRead,
    ResearchOutput,
    Source,
)

_PROMOTABLE_STATUSES = {CompanyStatus.DISCOVERED, CompanyStatus.RESEARCHING}


@dataclass(slots=True)
class ResearchSaveInput:
    output: ResearchOutput
    model: str
    prompt_version: str
    tokens_used: int
    cost_usd: float
    sources: list[Source]


class ResearchService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = CompanyResearchRepository(session)

    # -- reads --------------------------------------------------------------
    def get_current(self, company_id: uuid.UUID) -> CompanyResearchRead:
        research = self._repo.get_current(company_id)
        if research is None:
            raise NotFoundError(f"no research for company {company_id}")
        return CompanyResearchRead.model_validate(research)

    def get_current_or_none(self, company_id: uuid.UUID) -> CompanyResearch | None:
        return self._repo.get_current(company_id)

    def list_history(self, company_id: uuid.UUID) -> list[CompanyResearchVersionRead]:
        return [
            CompanyResearchVersionRead.model_validate(v)
            for v in self._repo.list_versions(company_id)
        ]

    def is_fresh(self, company_id: uuid.UUID, *, stale_days: int, prompt_version: str) -> bool:
        research = self._repo.get_current(company_id)
        if research is None:
            return False
        if research.prompt_version != prompt_version:
            return False
        cutoff = datetime.now(UTC) - timedelta(days=stale_days)
        return research.generated_at >= cutoff

    def select_targets(
        self,
        *,
        stale_days: int,
        prompt_version: str,
        limit: int,
        only_ids: list[uuid.UUID] | None = None,
    ) -> list[Company]:
        return self._repo.select_targets(
            stale_before=datetime.now(UTC) - timedelta(days=stale_days),
            current_version=prompt_version,
            limit=limit,
            only_ids=only_ids,
        )

    # -- write ------------------------------------------------------------------
    def save(self, company: Company, data: ResearchSaveInput) -> CompanyResearch:
        out = data.output
        current = self._repo.get_current(company.id)
        if current is not None:
            self._repo.archive(current)
            target = current
        else:
            target = CompanyResearch(company_id=company.id)
            self._repo.add_current(target)

        target.model = data.model
        target.prompt_version = data.prompt_version
        target.overview = out.overview.model_dump()
        target.technical = out.technical.model_dump()
        target.hiring_intel = out.hiring_intel.model_dump()
        target.business_intel = out.business_intel.model_dump()
        target.candidate_fit = out.candidate_fit.model_dump()
        target.why_this_company = out.why_this_company.model_dump()
        target.sources = [s.model_dump() for s in data.sources]
        target.tokens_used = data.tokens_used
        target.cost_usd = round(data.cost_usd, 4)
        target.confidence = round(out.confidence, 3)
        target.generated_at = datetime.now(UTC)

        self._promote(company, out)
        self._session.flush()
        return target

    def set_why_this_company(self, company_id: uuid.UUID, bullets: list[str]) -> CompanyResearch:
        research = self._repo.get_current(company_id)
        if research is None:
            raise NotFoundError(f"no research for company {company_id}")
        self._repo.archive(research)
        research.why_this_company = {"bullets": bullets}
        research.generated_at = datetime.now(UTC)
        self._session.flush()
        return research

    # -- helpers --------------------------------------------------------------
    @staticmethod
    def _promote(company: Company, out: ResearchOutput) -> None:
        if company.status in _PROMOTABLE_STATUSES:
            company.status = CompanyStatus.RESEARCHED
        if company.has_internships is None and out.hiring_intel.internship_openings:
            company.has_internships = True
        if not company.ai_domains:
            haystack = " ".join(
                [out.technical.ai_focus, *out.technical.technologies, out.overview.industry]
            ).lower()
            matched = sorted({d for d in AI_DOMAINS if d != "other" and d in haystack})
            if matched:
                company.ai_domains = matched
