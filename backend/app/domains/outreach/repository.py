"""Persistence for the outreach domain (resumes + outreach_messages)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, apply_sort, paginate
from app.core.responses import PageMeta
from app.domains.outreach.enums import ACTIVE_STATUSES, MessageStatus, OutreachType
from app.domains.outreach.models import OutreachMessage, Resume

_SORTABLE = {
    "created_at": OutreachMessage.created_at,
    "updated_at": OutreachMessage.updated_at,
    "personalization_score": OutreachMessage.personalization_score,
}
_ACTIVE = [s.value for s in ACTIVE_STATUSES]


@dataclass(slots=True)
class OutreachFilters:
    company_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    type: OutreachType | None = None
    status: MessageStatus | None = None
    min_score: int | None = None
    max_score: int | None = None
    needs_review: bool | None = None


class OutreachRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, message_id: uuid.UUID) -> OutreachMessage | None:
        return self._session.get(OutreachMessage, message_id)

    def _base(self, f: OutreachFilters) -> Select[tuple[OutreachMessage]]:
        stmt = select(OutreachMessage)
        if f.company_id is not None:
            stmt = stmt.where(OutreachMessage.company_id == f.company_id)
        if f.contact_id is not None:
            stmt = stmt.where(OutreachMessage.contact_id == f.contact_id)
        if f.type is not None:
            stmt = stmt.where(OutreachMessage.type == f.type.value)
        if f.status is not None:
            stmt = stmt.where(OutreachMessage.status == f.status.value)
        if f.min_score is not None:
            stmt = stmt.where(OutreachMessage.personalization_score >= f.min_score)
        if f.max_score is not None:
            stmt = stmt.where(OutreachMessage.personalization_score <= f.max_score)
        if f.needs_review is not None:
            stmt = stmt.where(OutreachMessage.needs_review.is_(f.needs_review))
        return stmt

    def list_page(
        self, f: OutreachFilters, params: PageParams
    ) -> tuple[list[OutreachMessage], PageMeta]:
        stmt = apply_sort(self._base(f), params.sort or "-created_at", _SORTABLE)
        return paginate(self._session, stmt, params)

    def active_message(
        self, company_id: uuid.UUID, contact_id: uuid.UUID | None, msg_type: OutreachType
    ) -> OutreachMessage | None:
        stmt = (
            select(OutreachMessage)
            .where(
                OutreachMessage.company_id == company_id,
                OutreachMessage.type == msg_type.value,
                OutreachMessage.status.in_(_ACTIVE),
            )
            .limit(1)
        )
        stmt = stmt.where(
            OutreachMessage.contact_id == contact_id
            if contact_id is not None
            else OutreachMessage.contact_id.is_(None)
        )
        return self._session.scalars(stmt).first()

    def cold_email_for(
        self, company_id: uuid.UUID, contact_id: uuid.UUID
    ) -> OutreachMessage | None:
        return self._session.scalars(
            select(OutreachMessage)
            .where(
                OutreachMessage.company_id == company_id,
                OutreachMessage.contact_id == contact_id,
                OutreachMessage.type == OutreachType.COLD_EMAIL.value,
            )
            .order_by(OutreachMessage.created_at.desc())
            .limit(1)
        ).first()

    def add(self, message: OutreachMessage) -> OutreachMessage:
        self._session.add(message)
        self._session.flush()
        return message

    # -- resumes --------------------------------------------------------------
    def get_resume(self, resume_id: uuid.UUID) -> Resume | None:
        return self._session.get(Resume, resume_id)

    def resume_by_key(self, key: str) -> Resume | None:
        return self._session.scalars(select(Resume).where(Resume.key == key)).first()

    def default_resume(self) -> Resume | None:
        return self._session.scalars(select(Resume).where(Resume.is_default.is_(True))).first()

    def list_resumes(self) -> list[Resume]:
        return list(self._session.scalars(select(Resume).order_by(Resume.key)).all())

    def resume_in_use(self, resume_id: uuid.UUID) -> bool:
        return bool(
            self._session.scalar(
                select(func.count())
                .select_from(OutreachMessage)
                .where(
                    OutreachMessage.resume_id == resume_id,
                    OutreachMessage.status.in_(_ACTIVE),
                )
            )
        )

    def add_resume(self, resume: Resume) -> Resume:
        self._session.add(resume)
        self._session.flush()
        return resume
