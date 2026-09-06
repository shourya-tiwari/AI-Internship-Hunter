"""Jobs use-cases: create (classify + dedup), read, list, update, delete."""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.pagination import PageParams
from app.core.responses import PageMeta
from app.domains.companies.models import Company
from app.domains.jobs.classification import classify_job
from app.domains.jobs.models import Job
from app.domains.jobs.repository import JobFilters, JobRepository
from app.domains.jobs.schemas import JobCreate, JobRead, JobUpdate


def _hash(text: str | None) -> str | None:
    return hashlib.sha256(text.encode()).hexdigest() if text else None


class JobService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = JobRepository(session)

    def get(self, job_id: uuid.UUID) -> JobRead:
        job = self._repo.get(job_id)
        if job is None:
            raise NotFoundError(f"no job with id {job_id}")
        return JobRead.model_validate(job)

    def list(self, filters: JobFilters, params: PageParams) -> tuple[list[JobRead], PageMeta]:
        jobs, meta = self._repo.list_page(filters, params)
        return [JobRead.model_validate(j) for j in jobs], meta

    def create(self, payload: JobCreate) -> JobRead:
        self._require_company(payload.company_id)
        url = str(payload.url)

        duplicate = self._repo.find_duplicate(
            url=url, ats_provider=payload.ats_provider, ats_job_id=payload.ats_job_id
        )
        if duplicate is not None:
            raise ConflictError(
                "this job posting is already tracked",
                extra={"existing_id": str(duplicate.id), "resource": "job"},
            )

        classification = classify_job(payload.title, payload.description)
        job = Job(
            company_id=payload.company_id,
            title=payload.title.strip(),
            url=url,
            ats_provider=payload.ats_provider,
            ats_job_id=payload.ats_job_id,
            location=payload.location,
            is_remote=payload.is_remote,
            employment_type=payload.employment_type,
            is_internship=(
                payload.is_internship
                if payload.is_internship is not None
                else classification.is_internship
            ),
            is_early_career=(
                payload.is_early_career
                if payload.is_early_career is not None
                else classification.is_early_career
            ),
            description=payload.description,
            description_hash=_hash(payload.description),
            posted_at=payload.posted_at,
            status=payload.status,
        )
        try:
            self._repo.add(job)
        except IntegrityError as exc:
            self._session.rollback()
            raise ConflictError("this job posting is already tracked") from exc
        return JobRead.model_validate(job)

    def update(self, job_id: uuid.UUID, payload: JobUpdate) -> JobRead:
        job = self._repo.get(job_id)
        if job is None:
            raise NotFoundError(f"no job with id {job_id}")

        data = payload.model_dump(exclude_unset=True)
        if "url" in data and data["url"] is not None:
            data["url"] = str(data["url"])
        if "description" in data:
            data["description_hash"] = _hash(data["description"])

        for field, value in data.items():
            setattr(job, field, value)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise ConflictError("another job already uses that URL") from exc
        return JobRead.model_validate(job)

    def delete(self, job_id: uuid.UUID) -> None:
        job = self._repo.get(job_id)
        if job is None:
            raise NotFoundError(f"no job with id {job_id}")
        self._session.delete(job)
        self._session.flush()

    def _require_company(self, company_id: uuid.UUID) -> None:
        exists = self._session.scalar(
            select(Company.id).where(Company.id == company_id, Company.deleted_at.is_(None))
        )
        if exists is None:
            raise UnprocessableError(
                detail="company_id does not refer to an existing company",
                errors=[{"field": "company_id", "code": "not_found", "message": "unknown company"}],
            )
