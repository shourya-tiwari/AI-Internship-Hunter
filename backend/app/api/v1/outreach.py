"""Outreach + resume endpoints (API_SPEC.md section 4.5, M5).

``/outreach`` is the drafted-message lifecycle (list / get / edit / approve /
reject) plus regeneration; ``/resumes`` manages the resume files the matcher
picks from. ``POST /pipeline/stages/outreach-gen:run`` (in ``pipeline.py``) drives
batch generation. ``approve`` marks the message ``approved`` **and** enqueues it for
sending (M6) - LinkedIn requests are approved but not enqueued.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import UnprocessableError
from app.core.pagination import PageParams, list_envelope
from app.core.responses import Envelope, ListEnvelope
from app.core.security import Principal, require_owner
from app.domains.email.enums import NON_TERMINAL, QueueStatus
from app.domains.email.repository import EmailQueueRepository
from app.domains.email.schemas import EmailQueueRead
from app.domains.email.service import EmailQueueService
from app.domains.outreach.enums import MessageStatus, OutreachType
from app.domains.outreach.models import OutreachMessage
from app.domains.outreach.repository import OutreachFilters
from app.domains.outreach.schemas import (
    OutreachMessageRead,
    OutreachPatch,
    OutreachRegenerateRequest,
    OutreachRejectRequest,
    ResumeRead,
)
from app.domains.outreach.service import OutreachService
from app.pipelines.outreach_gen import regenerate_message_sync


class OutreachApproveResult(BaseModel):
    message: OutreachMessageRead
    queue: EmailQueueRead | None = None


router = APIRouter(tags=["outreach"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]
PageDep = Annotated[PageParams, Depends(PageParams.as_dependency)]

_MAX_RESUME_BYTES = 5 * 1024 * 1024


def _filters(
    company_id: uuid.UUID | None = Query(None),
    contact_id: uuid.UUID | None = Query(None),
    type: OutreachType | None = Query(None),
    status_: MessageStatus | None = Query(None, alias="status"),
    needs_review: bool | None = Query(None),
    min_score: int | None = Query(None, ge=0, le=100),
) -> OutreachFilters:
    return OutreachFilters(
        company_id=company_id,
        contact_id=contact_id,
        type=type,
        status=status_,
        needs_review=needs_review,
        min_score=min_score,
    )


# --------------------------------------------------------------------------- #
# messages                                                                    #
# --------------------------------------------------------------------------- #


@router.get("/outreach", response_model=ListEnvelope[OutreachMessageRead])
def list_outreach(
    _: OwnerDep,
    session: DbDep,
    filters: Annotated[OutreachFilters, Depends(_filters)],
    params: PageDep,
) -> ListEnvelope[OutreachMessageRead]:
    items, meta = OutreachService(session).list_messages(filters, params)
    return list_envelope(items, meta)


@router.get("/outreach/{message_id}", response_model=Envelope[OutreachMessageRead])
def get_outreach(
    message_id: uuid.UUID, _: OwnerDep, session: DbDep
) -> Envelope[OutreachMessageRead]:
    return Envelope(data=OutreachService(session).get(message_id))


@router.patch("/outreach/{message_id}", response_model=Envelope[OutreachMessageRead])
def patch_outreach(
    message_id: uuid.UUID, payload: OutreachPatch, _: OwnerDep, session: DbDep
) -> Envelope[OutreachMessageRead]:
    if not payload.model_dump(exclude_unset=True):
        raise UnprocessableError(detail="no fields to update")
    msg = OutreachService(session).patch(message_id, payload)
    return Envelope(data=OutreachMessageRead.model_validate(msg))


@router.post("/outreach/{message_id}/regenerate", response_model=Envelope[OutreachMessageRead])
def regenerate_outreach(
    message_id: uuid.UUID, payload: OutreachRegenerateRequest, _: OwnerDep, session: DbDep
) -> Envelope[OutreachMessageRead]:
    """Supersede this draft and write a fresh, re-scored one (synchronous, one call)."""
    OutreachService(session).get(message_id)  # 404 if missing
    message = regenerate_message_sync(session, message_id, instructions=payload.instructions)
    return Envelope(data=OutreachMessageRead.model_validate(message))


@router.post("/outreach/{message_id}/approve", response_model=Envelope[OutreachApproveResult])
def approve_outreach(
    message_id: uuid.UUID, _: OwnerDep, session: DbDep
) -> Envelope[OutreachApproveResult]:
    """Approve the draft and enqueue it for sending (M6). LinkedIn requests are not enqueued."""
    read = OutreachService(session).approve(message_id)
    queue_row: EmailQueueRead | None = None
    if read.channel == "email":
        message = session.get(OutreachMessage, message_id)
        assert message is not None
        row = EmailQueueService(session).enqueue(message)
        queue_row = EmailQueueRead.model_validate(row, from_attributes=True)
    return Envelope(data=OutreachApproveResult(message=read, queue=queue_row))


@router.post("/outreach/{message_id}/reject", response_model=Envelope[OutreachMessageRead])
def reject_outreach(
    message_id: uuid.UUID, payload: OutreachRejectRequest, _: OwnerDep, session: DbDep
) -> Envelope[OutreachMessageRead]:
    """Reject the draft; if it was already enqueued, cancel the queue row too."""
    queue_row = EmailQueueRepository(session).by_message(message_id)
    if queue_row is not None and QueueStatus(queue_row.status) in NON_TERMINAL:
        EmailQueueService(session).cancel(queue_row.id, payload.reason)
        return Envelope(data=OutreachService(session).get(message_id))
    return Envelope(data=OutreachService(session).reject(message_id, payload.reason))


# --------------------------------------------------------------------------- #
# resumes                                                                     #
# --------------------------------------------------------------------------- #


@router.get("/resumes", response_model=Envelope[list[ResumeRead]])
def list_resumes(_: OwnerDep, session: DbDep) -> Envelope[list[ResumeRead]]:
    return Envelope(data=OutreachService(session).list_resumes())


@router.post("/resumes", response_model=Envelope[ResumeRead], status_code=status.HTTP_201_CREATED)
async def upload_resume(
    _: OwnerDep,
    session: DbDep,
    file: Annotated[UploadFile, File()],
    key: Annotated[str, Form()],
    label: Annotated[str, Form()] = "",
    tags: Annotated[str, Form()] = "",
    is_default: Annotated[bool, Form()] = False,
) -> Envelope[ResumeRead]:
    data = await file.read()
    if not data:
        raise UnprocessableError(detail="the uploaded file is empty")
    if len(data) > _MAX_RESUME_BYTES:
        raise UnprocessableError(detail="resume file exceeds the 5 MB limit")
    resume = OutreachService(session).create_resume(
        key=key,
        label=label or key,
        file_name=file.filename or f"{key}.pdf",
        data=data,
        content_type=file.content_type,
        tags=[t for t in tags.split(",") if t.strip()],
        is_default=is_default,
    )
    return Envelope(data=resume)


@router.delete("/resumes/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resume(resume_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Response:
    OutreachService(session).delete_resume(resume_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
