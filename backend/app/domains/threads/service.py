"""Conversation-threading use-cases (M8, ADR-030).

``record_outbound`` (called by the dispatcher after a send) upserts a thread and
arms the first follow-up timer. ``ingest_inbound`` (called by ``pipelines/reply_scan``)
is idempotent on ``gmail_message_id``: it classifies the message and, for a genuine
human reply, marks the thread ``replied``, pauses that company's queue, stops the
follow-up sequence, and flags a reply draft. NDRs feed the bounce handler; OOO
auto-replies are recorded but change nothing.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.events import (
    INTERVIEW_SCHEDULED,
    POSITIVE_REPLY,
    QUESTION_REPLY,
    QUEUE_PAUSED_BY_REPLY,
    REFERRAL_REPLY,
    REJECTION_REPLY,
    DomainEvent,
    publish,
)
from app.core.logging import get_logger
from app.core.pagination import PageParams
from app.core.responses import PageMeta
from app.domains.email.bounce import BounceService
from app.domains.email.models import EmailQueue
from app.domains.email.service import EmailQueueService
from app.domains.settings.service import SettingsService
from app.domains.threads.classify import Classification, classify, sentiment_for
from app.domains.threads.enums import DRAFT_WORTHY, GENUINE_INTENTS, ReplyIntent, ThreadStatus
from app.domains.threads.models import InboundMessage, Thread
from app.domains.threads.repository import ThreadFilters, ThreadRepository
from app.domains.threads.schemas import (
    InboundMessageRead,
    ThreadDetail,
    ThreadPatch,
    ThreadRead,
    TimelineEntry,
)
from app.integrations.gmail.base import InboundMessage as GmailInbound

logger = get_logger(__name__)

_INTENT_EVENT: dict[ReplyIntent, str] = {
    ReplyIntent.POSITIVE: POSITIVE_REPLY,
    ReplyIntent.QUESTION: QUESTION_REPLY,
    ReplyIntent.REJECTION: REJECTION_REPLY,
    ReplyIntent.REFERRAL: REFERRAL_REPLY,
}


@dataclass(slots=True)
class IngestResult:
    ingested: bool = False
    thread_id: uuid.UUID | None = None
    intent: str | None = None
    is_auto_reply: bool = False
    genuine_reply: bool = False
    queue_paused: int = 0
    bounced: bool = False
    draft_worthy: bool = False
    skipped: str | None = None


@dataclass(slots=True)
class OutboundInfo:
    gmail_thread_id: str
    company_id: uuid.UUID
    contact_id: uuid.UUID | None
    subject: str | None
    sent_at: datetime
    outreach_message_id: uuid.UUID
    is_followup: bool = False


class ThreadService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = ThreadRepository(session)
        self._settings = SettingsService(session)

    # -- outbound (dispatcher) --------------------------------------------
    def record_outbound(self, info: OutboundInfo) -> Thread:
        thread = self._repo.by_gmail_thread(info.gmail_thread_id)
        s = self._settings.get_effective_map()
        gap1 = int(s.get("followups.gap_days_1", 3) or 3)
        max_fu = int(s.get("followups.max", 2) or 2)
        followups_enabled = bool(s.get("followups.enabled", True))
        if thread is None:
            thread = Thread(
                company_id=info.company_id,
                contact_id=info.contact_id,
                gmail_thread_id=info.gmail_thread_id,
                subject=info.subject,
                status=ThreadStatus.AWAITING_REPLY.value,
                max_followups=max_fu,
                last_outbound_at=info.sent_at,
                next_followup_at=(
                    info.sent_at + timedelta(days=gap1) if followups_enabled and max_fu else None
                ),
            )
            self._repo.add(thread)
        else:
            thread.last_outbound_at = info.sent_at
            if thread.status == ThreadStatus.CLOSED.value and thread.closed_reason != "bounced":
                thread.status = ThreadStatus.AWAITING_REPLY.value
                thread.closed_reason = None
            self._session.flush()
        logger.info("thread_outbound_recorded", thread_id=str(thread.id), followup=info.is_followup)
        return thread

    # -- inbound (reply-scan) --------------------------------------------
    def ingest_inbound(self, msg: GmailInbound) -> IngestResult:
        if self._repo.inbound_by_gmail_id(msg.gmail_message_id) is not None:
            return IngestResult(skipped="already_ingested")

        cls = classify(
            headers=msg.headers,
            subject=msg.subject,
            body=msg.body_text,
            from_email=msg.from_email,
        )

        if cls.is_ndr:
            return self._handle_ndr(msg, cls)

        thread = self._repo.by_gmail_thread(msg.gmail_thread_id)
        if thread is None:
            return IngestResult(skipped="no_matching_thread")

        row = InboundMessage(
            thread_id=thread.id,
            gmail_message_id=msg.gmail_message_id,
            from_email=msg.from_email or None,
            subject=msg.subject or None,
            snippet=msg.snippet or None,
            body=msg.body_text or None,
            received_at=_aware(msg.received_at),
            is_auto_reply=cls.is_auto_reply,
            intent=cls.intent.value,
            processed_at=datetime.now(UTC),
        )
        self._repo.add_inbound(row)
        thread.last_inbound_at = _aware(msg.received_at)

        result = IngestResult(
            ingested=True,
            thread_id=thread.id,
            intent=cls.intent.value,
            is_auto_reply=cls.is_auto_reply,
        )

        if cls.is_auto_reply or cls.intent not in GENUINE_INTENTS:
            self._session.flush()
            logger.info("inbound_auto_reply", thread_id=str(thread.id))
            return result

        # genuine human reply
        thread.status = ThreadStatus.REPLIED.value
        thread.sentiment = sentiment_for(cls.intent)
        thread.closed_reason = "replied"
        thread.next_followup_at = None
        self._session.flush()

        queue_svc = EmailQueueService(self._session)
        result.genuine_reply = True
        result.queue_paused = queue_svc.pause_company_for_reply(thread.company_id)
        self._mark_originating_row_replied(queue_svc, thread)
        result.draft_worthy = cls.intent in DRAFT_WORTHY
        logger.info(
            "genuine_reply",
            thread_id=str(thread.id),
            intent=cls.intent.value,
            queue_paused=result.queue_paused,
        )

        from app.domains.companies.models import Company

        company = self._session.get(Company, thread.company_id)
        cname = company.name if company else "a company"
        event_name = _INTENT_EVENT.get(cls.intent)
        if event_name is not None:
            publish(
                DomainEvent(
                    name=event_name,
                    title=f"{cls.intent.value.title()} reply from {cname}",
                    summary=(thread.subject or msg.subject or "")[:200],
                    entity_type="thread",
                    entity_id=str(thread.id),
                    payload={
                        "company": cname,
                        "intent": cls.intent.value,
                        "dedup": f"reply:{msg.gmail_message_id}",
                    },
                ),
                self._session,
            )
        if result.queue_paused:
            publish(
                DomainEvent(
                    name=QUEUE_PAUSED_BY_REPLY,
                    title=f"Queue paused — reply from {cname}",
                    summary=f"{result.queue_paused} pending email(s) held pending your response",
                    entity_type="thread",
                    entity_id=str(thread.id),
                    payload={
                        "company": cname,
                        "held": result.queue_paused,
                        "dedup": f"queue_paused:{msg.gmail_message_id}",
                    },
                ),
                self._session,
            )
        return result

    def _handle_ndr(self, msg: GmailInbound, cls: Classification) -> IngestResult:
        recipient = cls.ndr_recipient
        thread = self._repo.by_gmail_thread(msg.gmail_thread_id)
        if thread is not None and not recipient:
            from app.domains.contacts.models import Contact

            contact = self._session.get(Contact, thread.contact_id) if thread.contact_id else None
            recipient = contact.email if contact and contact.email else None
        if thread is not None:
            self._repo.add_inbound(
                InboundMessage(
                    thread_id=thread.id,
                    gmail_message_id=msg.gmail_message_id,
                    from_email=msg.from_email or None,
                    subject=msg.subject or None,
                    snippet=msg.snippet or None,
                    body=msg.body_text or None,
                    received_at=_aware(msg.received_at),
                    is_auto_reply=False,
                    intent=ReplyIntent.BOUNCE.value,
                    processed_at=datetime.now(UTC),
                )
            )
            thread.status = ThreadStatus.CLOSED.value
            thread.closed_reason = "bounced"
            thread.next_followup_at = None
            self._session.flush()
        if recipient:
            BounceService(self._session).record_bounce(
                recipient, reason=msg.subject or "NDR", source="ndr"
            )
        logger.warning("inbound_ndr", recipient=recipient, thread=bool(thread))
        return IngestResult(
            ingested=bool(thread),
            thread_id=thread.id if thread else None,
            intent=ReplyIntent.BOUNCE.value,
            bounced=bool(recipient),
        )

    def _mark_originating_row_replied(self, queue_svc: EmailQueueService, thread: Thread) -> None:
        rows = self._session.scalars(
            select(EmailQueue).where(EmailQueue.gmail_thread_id == thread.gmail_thread_id)
        ).all()
        for row in rows:
            queue_svc.mark_replied(row)

    # -- reads -------------------------------------------------------------
    def get(self, thread_id: uuid.UUID) -> ThreadRead:
        thread = self._repo.get(thread_id)
        if thread is None:
            raise NotFoundError(f"no thread with id {thread_id}")
        return ThreadRead.model_validate(thread, from_attributes=True)

    def get_detail(self, thread_id: uuid.UUID) -> ThreadDetail:
        thread = self._repo.get(thread_id)
        if thread is None:
            raise NotFoundError(f"no thread with id {thread_id}")
        detail = ThreadDetail.model_validate(thread, from_attributes=True)
        detail.timeline = self._timeline(thread)
        detail.reply_draft_id = self._reply_draft_id(thread)
        return detail

    def list_threads(
        self, filters: ThreadFilters, params: PageParams
    ) -> tuple[list[ThreadRead], PageMeta]:
        rows, meta = self._repo.list_page(filters, params)
        return [ThreadRead.model_validate(r, from_attributes=True) for r in rows], meta

    def inbound_messages(self, thread_id: uuid.UUID) -> list[InboundMessageRead]:
        return [
            InboundMessageRead.model_validate(m, from_attributes=True)
            for m in self._repo.inbound_for_thread(thread_id)
        ]

    def patch(self, thread_id: uuid.UUID, payload: ThreadPatch) -> ThreadRead:
        thread = self._repo.get(thread_id)
        if thread is None:
            raise NotFoundError(f"no thread with id {thread_id}")
        data = payload.model_dump(exclude_unset=True)
        prev_sentiment = thread.sentiment
        for k, v in data.items():
            setattr(thread, k, v.value if hasattr(v, "value") else v)
        self._session.flush()
        if data.get("sentiment") == "interested" and prev_sentiment != "interested":
            from app.domains.companies.models import Company

            company = self._session.get(Company, thread.company_id)
            publish(
                DomainEvent(
                    name=INTERVIEW_SCHEDULED,
                    title=f"Interview / next step with {company.name if company else 'a company'}",
                    summary=(thread.subject or "")[:200],
                    entity_type="thread",
                    entity_id=str(thread.id),
                    payload={
                        "company": company.name if company else None,
                        "dedup": f"interview:{thread.id}",
                    },
                ),
                self._session,
            )
        return ThreadRead.model_validate(thread, from_attributes=True)

    # -- queue actions ---------------------------------------------------
    def resume_queue(self, thread_id: uuid.UUID) -> int:
        thread = self._repo.get(thread_id)
        if thread is None:
            raise NotFoundError(f"no thread with id {thread_id}")
        return EmailQueueService(self._session).resume_company(thread.company_id)

    def cancel_queue(self, thread_id: uuid.UUID) -> int:
        thread = self._repo.get(thread_id)
        if thread is None:
            raise NotFoundError(f"no thread with id {thread_id}")
        return EmailQueueService(self._session).cancel_company_queue(thread.company_id)

    # -- helpers -------------------------------------------------------------
    def _timeline(self, thread: Thread) -> list[TimelineEntry]:
        entries: list[TimelineEntry] = []
        rows = self._session.scalars(
            select(EmailQueue)
            .where(EmailQueue.gmail_thread_id == thread.gmail_thread_id)
            .order_by(EmailQueue.created_at)
        ).all()
        from app.domains.outreach.models import OutreachMessage

        for row in rows:
            m = self._session.get(OutreachMessage, row.outreach_message_id)
            entries.append(
                TimelineEntry(
                    kind="outbound",
                    at=row.sent_at or row.created_at,
                    type=m.type if m else "outreach",
                    status=row.status,
                    subject=m.subject if m else None,
                    body=m.body if m else None,
                )
            )
        for msg in self._repo.inbound_for_thread(thread.id):
            entries.append(
                TimelineEntry(
                    kind="inbound",
                    at=msg.received_at,
                    type="reply",
                    subject=msg.subject,
                    body=msg.body,
                    intent=msg.intent,
                    is_auto_reply=msg.is_auto_reply,
                )
            )
        entries.sort(key=lambda e: e.at)
        return entries

    def _reply_draft_id(self, thread: Thread) -> uuid.UUID | None:
        from app.domains.outreach.models import OutreachMessage

        return self._session.scalar(
            select(OutreachMessage.id)
            .where(
                OutreachMessage.company_id == thread.company_id,
                OutreachMessage.contact_id == thread.contact_id,
                OutreachMessage.type == "reply_draft",
                OutreachMessage.status == "draft",
            )
            .order_by(OutreachMessage.created_at.desc())
            .limit(1)
        )


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


__all__ = ["IngestResult", "OutboundInfo", "ThreadService"]
