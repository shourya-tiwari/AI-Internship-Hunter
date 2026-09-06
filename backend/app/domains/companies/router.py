"""HTTP routes for companies (owner only)."""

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
from app.domains.companies.enums import CompanyPriority, CompanyStatus
from app.domains.companies.repository import CompanyFilters
from app.domains.companies.schemas import CompanyCreate, CompanyRead, CompanyUpdate
from app.domains.companies.service import CompanyService

router = APIRouter(prefix="/companies", tags=["companies"])

OwnerDep = Annotated[Principal, Depends(require_owner)]
DbDep = Annotated[Session, Depends(get_db)]


def _filters(
    q: str | None = Query(None, description="Search name / domain"),
    status_: CompanyStatus | None = Query(None, alias="status"),
    priority: CompanyPriority | None = Query(None),
    ai_domain: str | None = Query(None),
    hiring_status: str | None = Query(None),
    has_internships: bool | None = Query(None),
    in_cooldown: bool | None = Query(None),
    created_after: datetime | None = Query(None),
) -> CompanyFilters:
    return CompanyFilters(
        q=q,
        status=status_,
        priority=priority,
        ai_domain=ai_domain,
        hiring_status=hiring_status,
        has_internships=has_internships,
        in_cooldown=in_cooldown,
        created_after=created_after,
    )


@router.get("", response_model=ListEnvelope[CompanyRead])
def list_companies(
    _: OwnerDep,
    session: DbDep,
    filters: Annotated[CompanyFilters, Depends(_filters)],
    params: Annotated[PageParams, Depends(PageParams.as_dependency)],
) -> ListEnvelope[CompanyRead]:
    items, meta = CompanyService(session).list(filters, params)
    return list_envelope(items, meta)


@router.post("", response_model=Envelope[CompanyRead], status_code=status.HTTP_201_CREATED)
def create_company(payload: CompanyCreate, _: OwnerDep, session: DbDep) -> Envelope[CompanyRead]:
    return Envelope(data=CompanyService(session).create(payload))


@router.get("/{company_id}", response_model=Envelope[CompanyRead])
def get_company(company_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[CompanyRead]:
    return Envelope(data=CompanyService(session).get(company_id))


@router.patch("/{company_id}", response_model=Envelope[CompanyRead])
def update_company(
    company_id: uuid.UUID, payload: CompanyUpdate, _: OwnerDep, session: DbDep
) -> Envelope[CompanyRead]:
    return Envelope(data=CompanyService(session).update(company_id, payload))


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_company(
    company_id: uuid.UUID,
    _: OwnerDep,
    session: DbDep,
    suppress: bool = Query(
        False, description="Also add the company's domain to the suppression list"
    ),
) -> Response:
    CompanyService(session).delete(company_id, suppress=suppress)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
