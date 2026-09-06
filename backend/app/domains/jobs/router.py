"""HTTP routes for jobs (owner only). Includes ``GET /companies/{id}/jobs``."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, list_envelope
from app.core.responses import Envelope, ListEnvelope
from app.core.security import Principal, require_owner
from app.domains.jobs.repository import JobFilters
from app.domains.jobs.schemas import JobCreate, JobRead, JobUpdate
from app.domains.jobs.service import JobService

router = APIRouter(tags=["jobs"])

OwnerDep = Annotated[Principal, Depends(require_owner)]
DbDep = Annotated[Session, Depends(get_db)]
PageDep = Annotated[PageParams, Depends(PageParams.as_dependency)]


def _filters(
    q: str | None = Query(None, description="Search title"),
    is_internship: bool | None = Query(None),
    is_early_career: bool | None = Query(None),
    status_: str | None = Query(None, alias="status"),
    employment_type: str | None = Query(None),
    posted_after: datetime | None = Query(None),
) -> JobFilters:
    return JobFilters(
        q=q,
        is_internship=is_internship,
        is_early_career=is_early_career,
        status=status_,
        employment_type=employment_type,
        posted_after=posted_after,
    )


@router.get("/jobs", response_model=ListEnvelope[JobRead])
def list_jobs(
    _: OwnerDep,
    session: DbDep,
    filters: Annotated[JobFilters, Depends(_filters)],
    params: PageDep,
    company_id: uuid.UUID | None = Query(None),
) -> ListEnvelope[JobRead]:
    filters.company_id = company_id
    items, meta = JobService(session).list(filters, params)
    return list_envelope(items, meta)


@router.get("/companies/{company_id}/jobs", response_model=ListEnvelope[JobRead])
def list_company_jobs(
    company_id: uuid.UUID,
    _: OwnerDep,
    session: DbDep,
    filters: Annotated[JobFilters, Depends(_filters)],
    params: PageDep,
) -> ListEnvelope[JobRead]:
    filters.company_id = company_id
    items, meta = JobService(session).list(filters, params)
    return list_envelope(items, meta)


@router.post("/jobs", response_model=Envelope[JobRead], status_code=status.HTTP_201_CREATED)
def create_job(payload: JobCreate, _: OwnerDep, session: DbDep) -> Envelope[JobRead]:
    return Envelope(data=JobService(session).create(payload))


@router.get("/jobs/{job_id}", response_model=Envelope[JobRead])
def get_job(job_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[JobRead]:
    return Envelope(data=JobService(session).get(job_id))


@router.patch("/jobs/{job_id}", response_model=Envelope[JobRead])
def update_job(
    job_id: uuid.UUID, payload: JobUpdate, _: OwnerDep, session: DbDep
) -> Envelope[JobRead]:
    return Envelope(data=JobService(session).update(job_id, payload))


@router.delete("/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Response:
    JobService(session).delete(job_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
