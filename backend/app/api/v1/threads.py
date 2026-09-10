"""Conversation-thread endpoints (API_SPEC.md section 4.7, M8)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, list_envelope
from app.core.responses import Envelope, ListEnvelope
from app.core.security import Principal, require_owner
from app.domains.outreach.schemas import OutreachMessageRead
from app.domains.threads.enums import ThreadStatus
from app.domains.threads.repository import ThreadFilters
from app.domains.threads.schemas import ThreadActionResult, ThreadDetail, ThreadPatch, ThreadRead
from app.domains.threads.service import ThreadService
from app.pipelines.outreach_gen import generate_reply_draft

router = APIRouter(prefix="/threads", tags=["threads"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]
PageDep = Annotated[PageParams, Depends(PageParams.as_dependency)]


def _filters(
    status_: ThreadStatus | None = Query(None, alias="status"),
    sentiment: str | None = Query(None),
    company_id: uuid.UUID | None = Query(None),
    followup_due_before: datetime | None = Query(None),
) -> ThreadFilters:
    return ThreadFilters(
        status=status_,
        sentiment=sentiment,
        company_id=company_id,
        followup_due_before=followup_due_before,
    )


@router.get("", response_model=ListEnvelope[ThreadRead])
def list_threads(
    _: OwnerDep,
    session: DbDep,
    filters: Annotated[ThreadFilters, Depends(_filters)],
    params: PageDep,
) -> ListEnvelope[ThreadRead]:
    items, meta = ThreadService(session).list_threads(filters, params)
    return list_envelope(items, meta)


@router.get("/{thread_id}", response_model=Envelope[ThreadDetail])
def get_thread(thread_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[ThreadDetail]:
    return Envelope(data=ThreadService(session).get_detail(thread_id))


@router.patch("/{thread_id}", response_model=Envelope[ThreadRead])
def patch_thread(
    thread_id: uuid.UUID, payload: ThreadPatch, _: OwnerDep, session: DbDep
) -> Envelope[ThreadRead]:
    return Envelope(data=ThreadService(session).patch(thread_id, payload))


@router.post("/{thread_id}/draft-reply", response_model=Envelope[OutreachMessageRead])
async def draft_reply(
    thread_id: uuid.UUID, _: OwnerDep, session: DbDep
) -> Envelope[OutreachMessageRead]:
    ThreadService(session).get(thread_id)  # 404 guard
    message = await generate_reply_draft(session, thread_id)
    if message is None:
        from app.core.errors import UnprocessableError

        raise UnprocessableError(detail="could not draft a reply for this thread")
    return Envelope(data=OutreachMessageRead.model_validate(message))


@router.post("/{thread_id}/resume-queue", response_model=Envelope[ThreadActionResult])
def resume_queue(thread_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[ThreadActionResult]:
    svc = ThreadService(session)
    resumed = svc.resume_queue(thread_id)
    return Envelope(data=ThreadActionResult(thread=svc.get(thread_id), affected=resumed))


@router.post("/{thread_id}/cancel-queue", response_model=Envelope[ThreadActionResult])
def cancel_queue(thread_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[ThreadActionResult]:
    svc = ThreadService(session)
    cancelled = svc.cancel_queue(thread_id)
    return Envelope(data=ThreadActionResult(thread=svc.get(thread_id), affected=cancelled))
