"""Contact-discovery pipeline endpoints (API_SPEC.md sections 4.2 / 4.4, M4).

``POST /companies/{id}/contacts:discover`` triggers a contact-discovery
``pipeline_run`` scoped to one company (``202`` + ``run_id``, like research).
``POST /contacts/{id}/verify-email`` re-runs enrichment + verification for one
contact synchronously and returns the updated record.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import NotFoundError
from app.core.responses import Envelope
from app.core.security import Principal, require_owner, require_owner_or_service
from app.domains.companies.repository import CompanyRepository
from app.domains.contacts.repository import ContactRepository
from app.domains.contacts.schemas import ContactRead
from app.pipelines.contact_discovery import reverify_contact_sync
from app.pipelines.models import RunTrigger
from app.pipelines.schemas import RunTriggerResponse
from app.pipelines.service import PipelineService
from app.workers.tasks import run_contact_discovery_task

router = APIRouter(tags=["contacts"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]
OwnerOrServiceDep = Annotated[Principal, Depends(require_owner_or_service)]


@router.post(
    "/companies/{company_id}/contacts:discover",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def discover_company_contacts(
    company_id: uuid.UUID, principal: OwnerOrServiceDep, session: DbDep
) -> Envelope[RunTriggerResponse]:
    if CompanyRepository(session).get(company_id) is None:
        raise NotFoundError(f"no company with id {company_id}")
    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run(
        "contact-discovery", trigger=trigger, correlation_id=None
    )
    session.commit()
    run_contact_discovery_task.delay(str(run.id), [str(company_id)], True, None)
    return Envelope(data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status))


@router.post("/contacts/{contact_id}/verify-email", response_model=Envelope[ContactRead])
def verify_contact_email(
    contact_id: uuid.UUID, _: OwnerDep, session: DbDep
) -> Envelope[ContactRead]:
    repo = ContactRepository(session)
    if repo.get(contact_id) is None:
        raise NotFoundError(f"no contact with id {contact_id}")
    reverify_contact_sync(session, contact_id)
    contact = repo.get(contact_id)
    assert contact is not None
    return Envelope(data=ContactRead.model_validate(contact))
