"""Persistence for `company_research` + `company_research_versions`."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.domains.companies.models import Company
from app.domains.research.models import CompanyResearch, CompanyResearchVersion

_COPIED_FIELDS = (
    "model",
    "prompt_version",
    "overview",
    "technical",
    "hiring_intel",
    "business_intel",
    "candidate_fit",
    "why_this_company",
    "sources",
    "tokens_used",
    "cost_usd",
    "confidence",
    "generated_at",
)


class CompanyResearchRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_current(self, company_id: uuid.UUID) -> CompanyResearch | None:
        return self._session.scalar(
            select(CompanyResearch).where(CompanyResearch.company_id == company_id)
        )

    def list_versions(self, company_id: uuid.UUID) -> list[CompanyResearchVersion]:
        return list(
            self._session.scalars(
                select(CompanyResearchVersion)
                .where(CompanyResearchVersion.company_id == company_id)
                .order_by(CompanyResearchVersion.generated_at.desc())
            ).all()
        )

    def archive(self, research: CompanyResearch) -> CompanyResearchVersion:
        """Copy ``research`` into the history table (call before overwriting it)."""
        version = CompanyResearchVersion(
            company_id=research.company_id,
            superseded_at=datetime.now(research.generated_at.tzinfo),
            **{f: getattr(research, f) for f in _COPIED_FIELDS},
        )
        self._session.add(version)
        self._session.flush()
        return version

    def add_current(self, research: CompanyResearch) -> CompanyResearch:
        """Stage a new current row; the caller flushes once fields are populated."""
        self._session.add(research)
        return research

    def select_targets(
        self,
        *,
        stale_before: datetime,
        current_version: str,
        limit: int,
        only_ids: list[uuid.UUID] | None = None,
    ) -> list[Company]:
        stmt = (
            select(Company)
            .outerjoin(CompanyResearch, CompanyResearch.company_id == Company.id)
            .where(Company.deleted_at.is_(None))
        )
        if only_ids is not None:
            return list(self._session.scalars(stmt.where(Company.id.in_(only_ids))).all())

        stmt = (
            stmt.where(
                or_(
                    CompanyResearch.id.is_(None),
                    CompanyResearch.generated_at < stale_before,
                    CompanyResearch.prompt_version != current_version,
                )
            )
            .order_by(Company.discovery_score.desc().nullslast(), Company.created_at)
            .limit(limit)
        )
        return list(self._session.scalars(stmt).all())
