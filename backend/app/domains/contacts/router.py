"""HTTP routes for contacts (owner only).

Includes the company-scoped listing ``GET /companies/{id}/contacts`` so the companies
domain never has to import this one.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, list_envelope
from app.core.responses import Envelope, ListEnvelope
from app.core.security import Principal, require_owner
from app.domains.contacts.enums import EmailStatus, RoleCategory
from app.domains.contacts.repository import ContactFilters
from app.domains.contacts.schemas import ContactCreate, ContactRead, ContactUpdate
from app.domains.contacts.service import ContactService

router = APIRouter(tags=["contacts"])

OwnerDep = Annotated[Principal, Depends(require_owner)]
DbDep = Annotated[Session, Depends(get_db)]
PageDep = Annotated[PageParams, Depends(PageParams.as_dependency)]


def _filters(
    q: str | None = Query(None, description="Search full name"),
    role_category: RoleCategory | None = Query(None),
    email_status: EmailStatus | None = Query(None),
    is_decision_maker: bool | None = Query(None),
    has_email: bool | None = Query(None),
) -> ContactFilters:
    return ContactFilters(
        q=q,
        role_category=role_category,
        email_status=email_status,
        is_decision_maker=is_decision_maker,
        has_email=has_email,
    )


@router.get("/contacts", response_model=ListEnvelope[ContactRead])
def list_contacts(
    _: OwnerDep,
    session: DbDep,
    filters: Annotated[ContactFilters, Depends(_filters)],
    params: PageDep,
    company_id: uuid.UUID | None = Query(None),
) -> ListEnvelope[ContactRead]:
    filters.company_id = company_id
    items, meta = ContactService(session).list(filters, params)
    return list_envelope(items, meta)


@router.get("/companies/{company_id}/contacts", response_model=ListEnvelope[ContactRead])
def list_company_contacts(
    company_id: uuid.UUID,
    _: OwnerDep,
    session: DbDep,
    filters: Annotated[ContactFilters, Depends(_filters)],
    params: PageDep,
) -> ListEnvelope[ContactRead]:
    filters.company_id = company_id
    items, meta = ContactService(session).list(filters, params)
    return list_envelope(items, meta)


@router.post("/contacts", response_model=Envelope[ContactRead], status_code=status.HTTP_201_CREATED)
def create_contact(payload: ContactCreate, _: OwnerDep, session: DbDep) -> Envelope[ContactRead]:
    return Envelope(data=ContactService(session).create(payload))


@router.get("/contacts/{contact_id}", response_model=Envelope[ContactRead])
def get_contact(contact_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[ContactRead]:
    return Envelope(data=ContactService(session).get(contact_id))


@router.patch("/contacts/{contact_id}", response_model=Envelope[ContactRead])
def update_contact(
    contact_id: uuid.UUID, payload: ContactUpdate, _: OwnerDep, session: DbDep
) -> Envelope[ContactRead]:
    return Envelope(data=ContactService(session).update(contact_id, payload))


@router.delete("/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(
    contact_id: uuid.UUID,
    _: OwnerDep,
    session: DbDep,
    suppress: bool = Query(
        False, description="Also add the contact's email to the suppression list"
    ),
) -> Response:
    ContactService(session).delete(contact_id, suppress=suppress)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
