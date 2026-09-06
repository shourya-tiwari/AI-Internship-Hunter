"""Persistence for the jobs domain."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.dedup import DuplicateMatcher
from app.core.pagination import PageParams, apply_sort, paginate
from app.core.responses import PageMeta
from app.domains.jobs.models import Job

_SORTABLE = {
    "title": Job.title,
    "posted_at": Job.posted_at,
    "discovered_at": Job.discovered_at,
    "created_at": Job.created_at,
    "updated_at": Job.updated_at,
}


@dataclass(slots=True)
class JobFilters:
    q: str | None = None
    company_id: uuid.UUID | None = None
    is_internship: bool | None = None
    is_early_career: bool | None = None
    status: str | None = None
    employment_type: str | None = None
    posted_after: datetime | None = None


class JobRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, job_id: uuid.UUID) -> Job | None:
        return self._session.get(Job, job_id)

    def _base_query(self, filters: JobFilters) -> Select[tuple[Job]]:
        stmt = select(Job)
        if filters.company_id is not None:
            stmt = stmt.where(Job.company_id == filters.company_id)
        if filters.q:
            stmt = stmt.where(Job.title.ilike(f"%{filters.q.strip()}%"))
        if filters.is_internship is not None:
            stmt = stmt.where(Job.is_internship.is_(filters.is_internship))
        if filters.is_early_career is not None:
            stmt = stmt.where(Job.is_early_career.is_(filters.is_early_career))
        if filters.status is not None:
            stmt = stmt.where(Job.status == filters.status)
        if filters.employment_type is not None:
            stmt = stmt.where(Job.employment_type == filters.employment_type)
        if filters.posted_after is not None:
            stmt = stmt.where(Job.posted_at >= filters.posted_after)
        return stmt

    def list_page(self, filters: JobFilters, params: PageParams) -> tuple[list[Job], PageMeta]:
        stmt = apply_sort(self._base_query(filters), params.sort or "-discovered_at", _SORTABLE)
        return paginate(self._session, stmt, params)

    def count_by_company(self, company_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
        if not company_ids:
            return {}
        rows = self._session.execute(
            select(
                Job.company_id,
                func.count().label("total"),
                func.count().filter(Job.is_internship.is_(True)).label("internships"),
            )
            .where(Job.company_id.in_(company_ids))
            .group_by(Job.company_id)
        ).all()
        return {r.company_id: (r.total, r.internships) for r in rows}

    def find_duplicate(
        self, *, url: str, ats_provider: str | None, ats_job_id: str | None
    ) -> Job | None:
        matcher = DuplicateMatcher(self._session)
        hit = matcher.exact(Job, Job.url == url)
        if hit:
            return hit
        if ats_provider and ats_job_id:
            return matcher.exact(
                Job, Job.ats_provider == ats_provider, Job.ats_job_id == ats_job_id
            )
        return None

    def add(self, job: Job) -> Job:
        self._session.add(job)
        self._session.flush()
        return job
