"""Outreach use-cases: message lifecycle + resume management.

Generation / scoring (the LLM work) lives in ``app.pipelines.outreach_gen``; this
service is the transaction boundary for writing a generated message
(:meth:`save_generation`) and for the manual lifecycle
(patch / approve / reject). One active (`draft`/`approved`) message per
``(company, contact, type)``; a regeneration supersedes the prior one.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.pagination import PageParams
from app.core.responses import PageMeta
from app.domains.outreach.enums import (
    CHANNEL_FOR_TYPE,
    RESUME_KEYS,
    MessageStatus,
    OutreachType,
)
from app.domains.outreach.models import OutreachMessage, Resume
from app.domains.outreach.repository import OutreachFilters, OutreachRepository
from app.domains.outreach.schemas import (
    OutreachDraft,
    OutreachMessageRead,
    OutreachPatch,
    PersonalizationScore,
    ResumeRead,
)
from app.integrations.storage.base import ResumeStorage, build_storage


@dataclass(slots=True)
class GenerationInput:
    company_id: uuid.UUID
    contact_id: uuid.UUID | None
    msg_type: OutreachType
    draft: OutreachDraft
    score: PersonalizationScore
    model: str
    prompt_version: str
    resume_id: uuid.UUID | None
    parent_message_id: uuid.UUID | None
    generations: list[dict[str, Any]]
    needs_review: bool


class OutreachService:
    def __init__(self, session: Session, *, storage: ResumeStorage | None = None) -> None:
        self._session = session
        self._repo = OutreachRepository(session)
        self._storage = storage or build_storage()

    # -- reads --------------------------------------------------------------
    def get(self, message_id: uuid.UUID) -> OutreachMessageRead:
        msg = self._repo.get(message_id)
        if msg is None:
            raise NotFoundError(f"no outreach message with id {message_id}")
        return OutreachMessageRead.model_validate(msg)

    def list_messages(
        self, filters: OutreachFilters, params: PageParams
    ) -> tuple[list[OutreachMessageRead], PageMeta]:
        rows, meta = self._repo.list_page(filters, params)
        return [OutreachMessageRead.model_validate(r) for r in rows], meta

    # -- write: generation ------------------------------------------------------
    def save_generation(self, data: GenerationInput) -> OutreachMessage:
        existing = self._repo.active_message(data.company_id, data.contact_id, data.msg_type)
        if existing is not None:
            existing.status = MessageStatus.SUPERSEDED.value
            self._session.flush()

        message = OutreachMessage(
            company_id=data.company_id,
            contact_id=data.contact_id,
            type=data.msg_type.value,
            channel=CHANNEL_FOR_TYPE[data.msg_type].value,
            parent_message_id=data.parent_message_id,
            status=MessageStatus.DRAFT.value,
            subject=data.draft.subject or None,
            body=data.draft.body,
            resume_id=data.resume_id,
            personalization_score=data.score.score,
            score_breakdown={
                "checks": [c.model_dump() for c in data.score.checks],
                "notes": data.score.notes,
            },
            generations=data.generations,
            needs_review=data.needs_review,
            model=data.model,
            prompt_version=data.prompt_version,
        )
        return self._repo.add(message)

    # -- write: lifecycle -----------------------------------------------------
    def patch(self, message_id: uuid.UUID, payload: OutreachPatch) -> OutreachMessage:
        msg = self._require_editable(message_id)
        data = payload.model_dump(exclude_unset=True)
        if data.get("resume_id") is not None and self._repo.get_resume(data["resume_id"]) is None:
            raise UnprocessableError(
                detail="resume_id does not refer to a resume",
                errors=[{"field": "resume_id", "code": "not_found", "message": "unknown"}],
            )
        for field, value in data.items():
            setattr(msg, field, value)
        msg.edited_by_user = True
        self._session.flush()
        return msg

    def approve(self, message_id: uuid.UUID) -> OutreachMessageRead:
        msg = self._require_editable(message_id)
        msg.status = MessageStatus.APPROVED.value
        self._session.flush()
        return OutreachMessageRead.model_validate(msg)

    def reject(self, message_id: uuid.UUID, reason: str | None) -> OutreachMessageRead:
        msg = self._repo.get(message_id)
        if msg is None:
            raise NotFoundError(f"no outreach message with id {message_id}")
        if msg.status in (MessageStatus.SENT.value, MessageStatus.SUPERSEDED.value):
            raise ConflictError(f"a {msg.status} message cannot be rejected")
        msg.status = MessageStatus.REJECTED.value
        msg.reject_reason = reason
        self._session.flush()
        return OutreachMessageRead.model_validate(msg)

    def apply_score(
        self, message_id: uuid.UUID, score: PersonalizationScore, *, threshold: int
    ) -> OutreachMessage:
        msg = self._repo.get(message_id)
        if msg is None:
            raise NotFoundError(f"no outreach message with id {message_id}")
        msg.personalization_score = score.score
        msg.score_breakdown = {
            "checks": [c.model_dump() for c in score.checks],
            "notes": score.notes,
        }
        msg.needs_review = score.score < threshold
        generations = list(msg.generations or [])
        generations.append(
            {
                "attempt": len(generations) + 1,
                "trigger": "edit",
                "score": score.score,
                "checks": [c.model_dump() for c in score.checks],
                "notes": score.notes,
                "at": datetime.now(UTC).isoformat(),
            }
        )
        msg.generations = generations
        self._session.flush()
        return msg

    def _require_editable(self, message_id: uuid.UUID) -> OutreachMessage:
        msg = self._repo.get(message_id)
        if msg is None:
            raise NotFoundError(f"no outreach message with id {message_id}")
        if msg.status not in (MessageStatus.DRAFT.value, MessageStatus.APPROVED.value):
            raise ConflictError(f"a {msg.status} message can no longer be edited")
        return msg

    # -- resumes --------------------------------------------------------------
    def list_resumes(self) -> list[ResumeRead]:
        return [ResumeRead.model_validate(r) for r in self._repo.list_resumes()]

    def create_resume(
        self,
        *,
        key: str,
        label: str,
        file_name: str,
        data: bytes,
        content_type: str | None,
        tags: list[str],
        is_default: bool,
    ) -> ResumeRead:
        key = key.strip().lower()
        if key not in RESUME_KEYS:
            raise UnprocessableError(
                detail=f"key must be one of {', '.join(RESUME_KEYS)}",
                errors=[{"field": "key", "code": "invalid", "message": "unknown resume key"}],
            )
        if self._repo.resume_by_key(key) is not None:
            raise ConflictError(
                f"a resume with key '{key}' already exists",
                extra={"resource": "resume"},
            )
        if is_default and (current := self._repo.default_resume()) is not None:
            current.is_default = False
            self._session.flush()

        storage_path = self._storage.save(file_name=file_name, data=data, content_type=content_type)
        resume = Resume(
            key=key,
            label=label.strip() or key,
            storage_path=storage_path,
            file_name=file_name,
            content_type=content_type,
            size_bytes=len(data),
            tags=[t.strip() for t in tags if t.strip()],
            is_default=is_default,
        )
        return ResumeRead.model_validate(self._repo.add_resume(resume))

    def delete_resume(self, resume_id: uuid.UUID) -> None:
        resume = self._repo.get_resume(resume_id)
        if resume is None:
            raise NotFoundError(f"no resume with id {resume_id}")
        if self._repo.resume_in_use(resume_id):
            raise ConflictError("this resume is attached to an active outreach message")
        self._storage.delete(resume.storage_path)
        self._session.delete(resume)
        self._session.flush()
