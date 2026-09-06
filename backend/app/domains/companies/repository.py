"""Persistence for the companies domain. No business rules."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.dedup import DuplicateMatcher, normalize_linkedin_url
from app.core.pagination import PageParams, apply_sort, paginate
from app.core.responses import PageMeta
from app.domains.companies.enums import CompanyPriority, CompanyStatus
from app.domains.companies.models import Company, CompanySource
from app.domains.companies.schemas import CompanyCounts
from app.domains.contacts.models import Contact
from app.domains.jobs.models import Job

_SORTABLE = {
    "name": Company.name,
    "created_at": Company.created_at,
    "updated_at": Company.updated_at,
    "discovery_score": Company.discovery_score,
    "priority": Company.priority,
    "status": Company.status,
}


@dataclass(slots=True)
class CompanyFilters:
    q: str | None = None
    status: CompanyStatus | None = None
    priority: CompanyPriority | None = None
    ai_domain: str | None = None
    hiring_status: str | None = None
    has_internships: bool | None = None
    in_cooldown: bool | None = None
    created_after: datetime | None = None


class CompanyRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # -- reads --------------------------------------------------------------
    def get(self, company_id: uuid.UUID, *, include_deleted: bool = False) -> Company | None:
        stmt = select(Company).where(Company.id == company_id)
        if not include_deleted:
            stmt = stmt.where(Company.deleted_at.is_(None))
        return self._session.scalars(stmt).first()

    def _base_query(self, filters: CompanyFilters) -> Select[tuple[Company]]:
        stmt = select(Company).where(Company.deleted_at.is_(None))
        if filters.q:
            like = f"%{filters.q.strip()}%"
            stmt = stmt.where(or_(Company.name.ilike(like), Company.domain.ilike(like)))
        if filters.status is not None:
            stmt = stmt.where(Company.status == filters.status)
        if filters.priority is not None:
            stmt = stmt.where(Company.priority == filters.priority)
        if filters.ai_domain:
            stmt = stmt.where(Company.ai_domains.contains([filters.ai_domain]))
        if filters.hiring_status:
            stmt = stmt.where(Company.hiring_status == filters.hiring_status)
        if filters.has_internships is not None:
            stmt = stmt.where(Company.has_internships.is_(filters.has_internships))
        if filters.in_cooldown is not None:
            now = func.now()
            predicate = and_(Company.cooldown_until.is_not(None), Company.cooldown_until > now)
            stmt = stmt.where(predicate if filters.in_cooldown else ~predicate)
        if filters.created_after is not None:
            stmt = stmt.where(Company.created_at >= filters.created_after)
        return stmt

    def list_page(
        self, filters: CompanyFilters, params: PageParams
    ) -> tuple[list[Company], PageMeta]:
        stmt = apply_sort(self._base_query(filters), params.sort or "-created_at", _SORTABLE)
        return paginate(self._session, stmt, params)

    def counts_for(self, company_ids: list[uuid.UUID]) -> dict[uuid.UUID, CompanyCounts]:
        if not company_ids:
            return {}
        job_rows = self._session.execute(
            select(
                Job.company_id,
                func.count().label("jobs"),
                func.count().filter(Job.is_internship.is_(True)).label("internships"),
            )
            .where(Job.company_id.in_(company_ids))
            .group_by(Job.company_id)
        ).all()
        contact_rows = self._session.execute(
            select(
                Contact.company_id,
                func.count().label("contacts"),
                func.count().filter(Contact.email.is_not(None)).label("with_email"),
            )
            .where(Contact.company_id.in_(company_ids), Contact.deleted_at.is_(None))
            .group_by(Contact.company_id)
        ).all()

        jobs = {r.company_id: (r.jobs, r.internships) for r in job_rows}
        contacts = {r.company_id: (r.contacts, r.with_email) for r in contact_rows}
        result: dict[uuid.UUID, CompanyCounts] = {}
        for cid in company_ids:
            j, interns = jobs.get(cid, (0, 0))
            c, with_email = contacts.get(cid, (0, 0))
            result[cid] = CompanyCounts(
                jobs=j, internships=interns, contacts=c, contacts_with_email=with_email
            )
        return result

    # -- dedup ------------------------------------------------------------------
    def find_duplicate(
        self, *, name: str, domain: str | None, linkedin_url: str | None
    ) -> Company | None:
        """Domain and LinkedIn URL are authoritative. Fuzzy name matching is only a
        fallback for entries with no domain - two companies with distinct domains are
        distinct even if their names look alike."""
        matcher = DuplicateMatcher(self._session)
        alive = Company.deleted_at.is_(None)
        if domain:
            hit = matcher.exact(Company, Company.domain == domain, extra=alive)
            if hit:
                return hit
        normalized_li = normalize_linkedin_url(linkedin_url)
        if normalized_li:
            hit = matcher.exact(Company, Company.linkedin_url == normalized_li, extra=alive)
            if hit:
                return hit
        if domain:
            return None
        return matcher.fuzzy_name(Company, Company.name, name, extra=alive)

    # -- writes ---------------------------------------------------------------
    def add(self, company: Company) -> Company:
        self._session.add(company)
        self._session.flush()
        return company

    def add_source(
        self,
        company: Company,
        *,
        source_key: str,
        url: str | None = None,
        external_id: str | None = None,
    ) -> None:
        self._session.add(
            CompanySource(
                company_id=company.id,
                source_key=source_key,
                url=url,
                external_id=external_id,
            )
        )
        self._session.flush()

    def upsert_source(
        self,
        company_id: uuid.UUID,
        *,
        source_key: str,
        external_id: str | None,
        url: str | None,
        raw_payload: dict[str, Any] | None,
    ) -> bool:
        """Insert a ``company_sources`` row or bump ``last_seen_at`` on an existing one.

        Returns ``True`` when a new provenance row was created.
        """
        if external_id is not None:
            existing = self._session.scalar(
                select(CompanySource).where(
                    CompanySource.source_key == source_key,
                    CompanySource.external_id == external_id,
                )
            )
        else:
            existing = self._session.scalar(
                select(CompanySource).where(
                    CompanySource.company_id == company_id,
                    CompanySource.source_key == source_key,
                    CompanySource.external_id.is_(None),
                )
            )
        now = func.now()
        if existing is not None:
            existing.last_seen_at = now
            if url:
                existing.url = url
            if raw_payload is not None:
                existing.raw_payload = raw_payload
            self._session.flush()
            return False
        self._session.add(
            CompanySource(
                company_id=company_id,
                source_key=source_key,
                external_id=external_id,
                url=url,
                raw_payload=raw_payload,
            )
        )
        self._session.flush()
        return True

    def slug_exists(self, slug: str) -> bool:
        return self._session.scalar(select(Company.id).where(Company.slug == slug)) is not None
