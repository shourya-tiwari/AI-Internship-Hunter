"""The `email_queue` state machine (ADR-019).

Every transition lives here, validates the source state, updates the row, and
appends an ``email_events`` row + a structured log line. Nothing else in the
codebase writes ``email_queue.status``. Content generation is M5's job; sending
I/O is the dispatcher's (``workers/tasks.drain_email_queue``) - this service only
moves state and records the trail.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.events import EMAIL_SENT, DomainEvent, publish
from app.core.logging import get_logger
from app.core.pagination import PageParams
from app.core.responses import PageMeta
from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.email.enums import (
    COOLDOWN_COMPANY,
    COOLDOWN_QUEUE_PAUSED,
    COOLDOWN_REPLY_PAUSE,
    COOLDOWN_SERIALIZE,
    NON_TERMINAL,
    EventType,
    QueueStatus,
    SendMode,
)
from app.domains.email.models import EmailQueue
from app.domains.email.policy import SendingSnapshot, resolve_mode, within_window
from app.domains.email.repository import (
    EmailQueueRepository,
    QueueFilters,
    backoff_delay,
    day_start_in_tz,
)
from app.domains.email.schemas import (
    EmailEventRead,
    EmailQueueDetail,
    EmailQueueRead,
    MessageSnapshot,
    QueueStatusSummary,
)
from app.domains.outreach.enums import MessageStatus
from app.domains.outreach.models import OutreachMessage
from app.domains.profile.models import Profile
from app.domains.settings.service import SettingsService
from app.domains.suppression.service import SuppressionService

logger = get_logger(__name__)


class EmailNotSendableError(ConflictError):
    """The queue row is not in a state that this operation allows."""


@dataclass(slots=True)
class SendContext:
    """Everything the dispatcher needs to send one row (no ORM leaks to Gmail)."""

    queue_id: uuid.UUID
    to_email: str
    subject: str
    body: str
    from_email: str | None
    from_name: str | None
    thread_id: str | None
    resume_storage_path: str | None
    resume_filename: str | None
    is_followup: bool


class EmailQueueService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = EmailQueueRepository(session)
        self._settings = SettingsService(session)
        self._suppression = SuppressionService(session)

    # -- reads --------------------------------------------------------------
    def get(self, queue_id: uuid.UUID) -> EmailQueue:
        row = self._repo.get(queue_id)
        if row is None:
            raise NotFoundError(f"no email-queue row with id {queue_id}")
        return row

    def get_detail(self, queue_id: uuid.UUID) -> EmailQueueDetail:
        row = self.get(queue_id)
        detail = EmailQueueDetail.model_validate(row, from_attributes=True)
        detail.events = [
            EmailEventRead.model_validate(e, from_attributes=True)
            for e in self._repo.events_for(queue_id)
        ]
        msg = self._session.get(OutreachMessage, row.outreach_message_id)
        if msg is not None:
            detail.message = MessageSnapshot(
                id=msg.id,
                type=msg.type,
                subject=msg.subject,
                body=msg.body,
                resume_key=msg.resume.key if msg.resume else None,
                personalization_score=msg.personalization_score,
            )
        return detail

    def list_rows(
        self, filters: QueueFilters, params: PageParams
    ) -> tuple[list[EmailQueueRead], PageMeta]:
        rows, meta = self._repo.list_page(filters, params)
        return [EmailQueueRead.model_validate(r, from_attributes=True) for r in rows], meta

    # -- enqueue (called from /outreach/{id}/approve, followups, bulk) -----
    def resolve_mode(self, company: Company | None) -> SendMode:
        raw = resolve_mode(
            self._settings.get_effective_map(),
            company_id=str(company.id) if company else None,
            priority=(company.priority.value if company and company.priority else None),
        )
        return SendMode.BULK if raw == "bulk" else SendMode.MANUAL

    def enqueue(
        self,
        message: OutreachMessage,
        *,
        mode: SendMode | None = None,
        scheduled_for: datetime | None = None,
    ) -> EmailQueue:
        if message.type == "linkedin_request":
            raise ConflictError("LinkedIn requests are not sent through the email queue")
        contact = self._require_contact(message)
        to_email = (contact.email or "").strip().lower()
        if not to_email:
            raise ConflictError("the contact has no verified email address")
        if self._suppression.is_suppressed(to_email):
            raise ConflictError(f"{to_email} is on the suppression list")

        existing = self._repo.by_message(message.id)
        if existing is not None and existing.status != QueueStatus.CANCELLED.value:
            raise ConflictError(
                "this message is already in the send queue",
                extra={"existing_id": str(existing.id), "resource": "email_queue"},
            )

        company = self._session.get(Company, message.company_id)
        resolved = mode or self.resolve_mode(company)
        now = datetime.now(UTC)
        cooldown_reason = self._cooldown_reason(company, message.id, now)

        row = existing or EmailQueue(outreach_message_id=message.id)
        row.company_id = message.company_id
        row.contact_id = contact.id
        row.to_email = to_email
        row.mode = resolved.value
        row.attempts = 0
        row.last_error = None
        row.force_send = False
        row.priority = _priority_for(company)
        row.max_attempts = int(self._settings.get_value("sending.max_attempts") or 5)
        if cooldown_reason is not None:
            row.status = QueueStatus.WAITING_COOLDOWN.value
            row.cooldown_reason = cooldown_reason
            row.scheduled_for = self._cooldown_until_for(company, now)
        else:
            row.status = QueueStatus.SCHEDULED.value
            row.cooldown_reason = None
            row.scheduled_for = _aware(scheduled_for) if scheduled_for else now
        if existing is None:
            self._repo.add(row)
        else:
            self._session.flush()

        self._event(
            row,
            EventType.QUEUED,
            {"mode": resolved.value, "to_email": to_email, "deferred": cooldown_reason},
        )
        if cooldown_reason is None:
            self._event(row, EventType.SCHEDULED, {"scheduled_for": row.scheduled_for.isoformat()})
        logger.info("email_enqueued", queue_id=str(row.id), status=row.status, mode=resolved.value)
        return row

    def _cooldown_reason(
        self, company: Company | None, message_id: uuid.UUID, now: datetime
    ) -> str | None:
        if company is None:
            return None
        if company.queue_paused:
            return COOLDOWN_QUEUE_PAUSED
        if company.cooldown_until and _aware(company.cooldown_until) > now:
            return COOLDOWN_COMPANY
        if self._repo.has_live_row(company.id, exclude_message_id=message_id):
            return COOLDOWN_SERIALIZE
        return None

    def _cooldown_until_for(self, company: Company | None, now: datetime) -> datetime:
        if company and company.cooldown_until and _aware(company.cooldown_until) > now:
            return _aware(company.cooldown_until)
        return now  # serialize / queue-paused: promote as soon as the blocker clears

    # -- operator transitions ---------------------------------------------
    def approve(self, queue_id: uuid.UUID) -> EmailQueue:
        row = self.get(queue_id)
        if row.status == QueueStatus.SCHEDULED.value:
            return row  # already approved / idempotent
        if row.status != QueueStatus.WAITING_APPROVAL.value:
            raise EmailNotSendableError(f"a {row.status} row cannot be approved")
        row.status = QueueStatus.SCHEDULED.value
        row.scheduled_for = row.scheduled_for or datetime.now(UTC)
        self._session.flush()
        self._event(row, EventType.APPROVED, {})
        self._event(row, EventType.SCHEDULED, {})
        return row

    def send_now(self, queue_id: uuid.UUID) -> EmailQueue:
        row = self.get(queue_id)
        if row.status in (QueueStatus.SENDING.value, QueueStatus.SENT.value):
            raise EmailNotSendableError(f"a {row.status} row cannot be sent again")
        if row.status in (QueueStatus.CANCELLED.value, QueueStatus.CLOSED.value):
            raise EmailNotSendableError(f"a {row.status} row cannot be sent")
        if bool(self._settings.get_value("sending.global_paused")):
            raise EmailNotSendableError("sending is globally paused")
        if self._suppression.is_suppressed(row.to_email):
            raise EmailNotSendableError(f"{row.to_email} is on the suppression list")
        row.status = QueueStatus.SCHEDULED.value
        row.force_send = True
        row.scheduled_for = datetime.now(UTC)
        row.cooldown_reason = None
        self._session.flush()
        self._event(row, EventType.SCHEDULED, {"force_send": True})
        return row

    def cancel(self, queue_id: uuid.UUID, reason: str | None) -> EmailQueue:
        row = self.get(queue_id)
        if QueueStatus(row.status) not in NON_TERMINAL:
            raise EmailNotSendableError(f"a {row.status} row cannot be cancelled")
        row.status = QueueStatus.CANCELLED.value
        self._session.flush()
        self._event(row, EventType.CANCELLED, {"reason": reason})
        self._sync_message_status(row, MessageStatus.REJECTED, reason)
        return row

    def reschedule(
        self, queue_id: uuid.UUID, *, scheduled_for: datetime | None, priority: int | None
    ) -> EmailQueue:
        row = self.get(queue_id)
        if row.status not in (
            QueueStatus.SCHEDULED.value,
            QueueStatus.WAITING_COOLDOWN.value,
            QueueStatus.WAITING_APPROVAL.value,
            QueueStatus.FAILED.value,
        ):
            raise EmailNotSendableError(f"a {row.status} row cannot be rescheduled")
        if scheduled_for is not None:
            row.scheduled_for = _aware(scheduled_for)
            if row.status == QueueStatus.FAILED.value:
                row.status = QueueStatus.SCHEDULED.value
        if priority is not None:
            row.priority = priority
        self._session.flush()
        self._event(
            row,
            EventType.RESCHEDULED,
            {
                "scheduled_for": row.scheduled_for.isoformat() if row.scheduled_for else None,
                "priority": row.priority,
            },
        )
        return row

    def reorder(self, ordered_ids: list[uuid.UUID]) -> list[EmailQueue]:
        """Assign ascending priorities (10, 20, …) in the given order."""
        rows = []
        for i, qid in enumerate(ordered_ids, start=1):
            row = self.get(qid)
            row.priority = i * 10
            rows.append(row)
        self._session.flush()
        return rows

    def retry(self, queue_id: uuid.UUID) -> EmailQueue:
        row = self.get(queue_id)
        if row.status != QueueStatus.FAILED.value:
            raise EmailNotSendableError(f"only a failed row can be retried (this is {row.status})")
        row.status = QueueStatus.SCHEDULED.value
        row.attempts = 0
        row.last_error = None
        row.scheduled_for = datetime.now(UTC)
        self._session.flush()
        self._event(row, EventType.SCHEDULED, {"manual_retry": True})
        return row

    # -- dispatcher-driven transitions ----------------------------------
    def to_send_context(self, row: EmailQueue) -> SendContext | None:
        msg = self._session.get(OutreachMessage, row.outreach_message_id)
        if msg is None:
            return None
        profile = _profile(self._session)
        parent = (
            self._session.get(OutreachMessage, msg.parent_message_id)
            if msg.parent_message_id
            else None
        )
        return SendContext(
            queue_id=row.id,
            to_email=row.to_email,
            subject=msg.subject or (parent.subject if parent else "") or "Following up",
            body=msg.body,
            from_email=profile.from_email if profile else None,
            from_name=profile.full_name if profile else None,
            thread_id=row.gmail_thread_id or (self._parent_thread(msg)),
            resume_storage_path=msg.resume.storage_path if msg.resume else None,
            resume_filename=msg.resume.file_name if msg.resume else None,
            is_followup=msg.type in ("follow_up_1", "follow_up_2"),
        )

    def mark_sending(self, row: EmailQueue) -> None:
        row.status = QueueStatus.SENDING.value
        row.attempts += 1
        self._session.flush()
        self._event(row, EventType.SENDING, {"attempt": row.attempts})

    def mark_sent(self, row: EmailQueue, *, gmail_message_id: str, gmail_thread_id: str) -> None:
        now = datetime.now(UTC)
        row.status = QueueStatus.SENT.value
        row.sent_at = now
        row.gmail_message_id = gmail_message_id
        row.gmail_thread_id = gmail_thread_id or row.gmail_thread_id
        row.last_error = None
        row.force_send = False
        self._apply_company_cooldown(row.company_id, now)
        self._session.flush()
        self._event(
            row,
            EventType.SENT,
            {"gmail_message_id": gmail_message_id, "gmail_thread_id": row.gmail_thread_id},
        )
        self._sync_message_status(row, MessageStatus.SENT, None)
        company = self._session.get(Company, row.company_id)
        publish(
            DomainEvent(
                name=EMAIL_SENT,
                title=f"Email sent to {row.to_email}",
                summary=f"{company.name if company else 'company'} — {row.mode} mode",
                entity_type="email_queue",
                entity_id=str(row.id),
                payload={
                    "to_email": row.to_email,
                    "company": company.name if company else None,
                    "mode": row.mode,
                    "dedup": f"email_sent:{row.id}",
                },
            ),
            self._session,
        )
        logger.info("email_sent", queue_id=str(row.id), to=row.to_email)

    def mark_failed(self, row: EmailQueue, error: str, *, permanent: bool) -> None:
        row.last_error = error[:1000]
        base = int(self._settings.get_value("sending.retry_base_seconds") or 300)
        if permanent or row.attempts >= row.max_attempts:
            row.status = QueueStatus.FAILED.value
            row.force_send = False
            self._session.flush()
            self._event(
                row,
                EventType.SEND_FAILED,
                {"error": row.last_error, "attempts": row.attempts, "permanent": permanent},
            )
            logger.warning(
                "email_send_failed", queue_id=str(row.id), error=error, permanent=permanent
            )
            return
        row.status = QueueStatus.SCHEDULED.value
        row.scheduled_for = datetime.now(UTC) + backoff_delay(row.attempts, base_seconds=base)
        self._session.flush()
        self._event(
            row,
            EventType.RETRY_SCHEDULED,
            {
                "error": row.last_error,
                "attempts": row.attempts,
                "next_attempt": row.scheduled_for.isoformat(),
            },
        )

    def defer_to_cooldown(self, row: EmailQueue, reason: str, retry_at: datetime | None) -> None:
        row.status = QueueStatus.WAITING_COOLDOWN.value
        row.cooldown_reason = reason
        if retry_at is not None:
            row.scheduled_for = _aware(retry_at)
        self._session.flush()
        self._event(
            row,
            EventType.COOLDOWN_APPLIED,
            {
                "reason": reason,
                "retry_at": row.scheduled_for.isoformat() if row.scheduled_for else None,
            },
        )

    def cancel_suppressed(self, row: EmailQueue) -> None:
        row.status = QueueStatus.CANCELLED.value
        self._session.flush()
        self._event(row, EventType.SUPPRESSED, {"to_email": row.to_email})
        self._sync_message_status(row, MessageStatus.REJECTED, "suppressed")
        logger.warning("email_cancelled_suppressed", queue_id=str(row.id), to=row.to_email)

    def promote_cooldown_rows(self, *, now: datetime | None = None) -> int:
        """Promote at most one ``waiting_cooldown`` row per company back to ``scheduled``.

        Preserves the "one active outreach per company" invariant (ADR-009/029): a
        company that already has a ``scheduled``/``sending`` row is skipped, so
        siblings drain one per cooldown window.
        """
        now = now or datetime.now(UTC)
        promoted = 0
        seen: set[uuid.UUID] = set()
        for row in self._repo.promotable_cooldown_rows(now=now):
            if row.company_id in seen or self._repo.company_has_active_send(row.company_id):
                continue
            seen.add(row.company_id)
            row.status = QueueStatus.SCHEDULED.value
            row.cooldown_reason = None
            row.scheduled_for = now
            self._session.flush()
            self._event(row, EventType.SCHEDULED, {"promoted_from": "waiting_cooldown"})
            promoted += 1
        return promoted

    # -- bulk automation (M7) --------------------------------------------------
    def sendable_messages(
        self, *, company_ids: list[uuid.UUID] | None = None, limit: int = 200
    ) -> list[OutreachMessage]:
        """`approved` email outreach messages that have no live queue row yet."""
        stmt = (
            select(OutreachMessage)
            .where(
                OutreachMessage.status == MessageStatus.APPROVED.value,
                OutreachMessage.channel == "email",
                OutreachMessage.contact_id.is_not(None),
            )
            .order_by(OutreachMessage.created_at)
            .limit(limit)
        )
        if company_ids:
            stmt = stmt.where(OutreachMessage.company_id.in_(company_ids))
        out: list[OutreachMessage] = []
        for msg in self._session.scalars(stmt).all():
            existing = self._repo.by_message(msg.id)
            if existing is None or existing.status == QueueStatus.CANCELLED.value:
                out.append(msg)
        return out

    def bulk_enqueue(
        self,
        *,
        company_ids: list[uuid.UUID] | None = None,
        dry_run: bool = False,
        seed: int | None = None,
    ) -> dict[str, object]:
        from app.domains.email.policy import plan_slots
        from app.domains.email.repository import day_start_in_tz

        messages = self.sendable_messages(company_ids=company_ids)
        s = self._settings.get_effective_map()
        snap = SendingSnapshot.from_settings(s, profile_tz=_profile_tz(self._session))
        now = datetime.now(UTC)
        sent_today = self._repo.sent_today(tz_now_start=day_start_in_tz(now, snap.tz))
        first = self._repo.first_send_at()

        slots = plan_slots(
            len(messages),
            snap=snap,
            now=now,
            first_send_at=first,
            sent_today=sent_today,
            seed=seed,
        )
        preview: list[dict[str, object]] = []
        scheduled = deferred = 0
        for msg, slot in zip(messages, slots, strict=False):
            company = self._session.get(Company, msg.company_id)
            reason = self._cooldown_reason(company, msg.id, now)
            when = slot if reason is None else self._cooldown_until_for(company, now)
            preview.append(
                {
                    "outreach_message_id": str(msg.id),
                    "company_id": str(msg.company_id),
                    "scheduled_for": when.isoformat(),
                    "status": "waiting_cooldown" if reason else "scheduled",
                    "cooldown_reason": reason,
                }
            )
            if reason is None:
                scheduled += 1
            else:
                deferred += 1
            if not dry_run:
                # enqueue serializes same-company siblings automatically via has_live_row
                self.enqueue(msg, mode=SendMode.BULK, scheduled_for=slot)
        return {
            "selected": len(messages),
            "scheduled": scheduled,
            "deferred": deferred,
            "dry_run": dry_run,
            "preview": preview,
        }

    # -- reply-aware transitions (M8) ---------------------------------------
    def mark_replied(self, row: EmailQueue) -> None:
        if row.status not in (QueueStatus.SENT.value, QueueStatus.FOLLOWUP_DUE.value):
            return
        row.status = QueueStatus.REPLIED.value
        self._session.flush()
        self._event(row, EventType.REPLIED, {})

    def mark_closed(self, row: EmailQueue, reason: str) -> None:
        if row.status in (
            QueueStatus.CANCELLED.value,
            QueueStatus.CLOSED.value,
            QueueStatus.REPLIED.value,
        ):
            return
        row.status = QueueStatus.CLOSED.value
        self._session.flush()
        self._event(row, EventType.CLOSED, {"reason": reason})

    def pause_company_for_reply(self, company_id: uuid.UUID) -> int:
        paused = 0
        for row in self._repo.non_terminal_rows_for_company(company_id):
            if row.status in (QueueStatus.SENT.value,):
                continue
            row.status = QueueStatus.WAITING_COOLDOWN.value
            row.cooldown_reason = COOLDOWN_REPLY_PAUSE
            paused += 1
            self._event(row, EventType.QUEUE_PAUSED_BY_REPLY, {})
        if paused:
            self._session.flush()
        return paused

    def resume_company(self, company_id: uuid.UUID) -> int:
        now = datetime.now(UTC)
        resumed = 0
        for row in self._repo.non_terminal_rows_for_company(company_id):
            if (
                row.status == QueueStatus.WAITING_COOLDOWN.value
                and row.cooldown_reason == COOLDOWN_REPLY_PAUSE
            ):
                row.status = QueueStatus.SCHEDULED.value
                row.cooldown_reason = None
                row.scheduled_for = now
                resumed += 1
                self._event(row, EventType.RESUMED, {})
        if resumed:
            self._session.flush()
        return resumed

    def cancel_company_queue(self, company_id: uuid.UUID) -> int:
        cancelled = 0
        for row in self._repo.non_terminal_rows_for_company(company_id):
            if QueueStatus(row.status) in NON_TERMINAL:
                row.status = QueueStatus.CANCELLED.value
                self._event(row, EventType.CANCELLED, {"reason": "company queue cancelled"})
                self._sync_message_status(row, MessageStatus.REJECTED, "company queue cancelled")
                cancelled += 1
        if cancelled:
            self._session.flush()
        return cancelled

    # -- status summary --------------------------------------------------------
    def status_summary(self, *, gmail_connected: bool) -> QueueStatusSummary:
        s = self._settings.get_effective_map()
        snap = SendingSnapshot.from_settings(s, profile_tz=_profile_tz(self._session))
        now = datetime.now(UTC)
        sent_today = self._repo.sent_today(tz_now_start=day_start_in_tz(now, snap.tz))
        sent_hour = self._repo.sent_this_hour(now=now)
        first = self._repo.first_send_at()
        from app.domains.email.policy import effective_daily_cap

        return QueueStatusSummary(
            global_paused=snap.global_paused,
            sent_today=sent_today,
            daily_cap=snap.daily_cap,
            effective_daily_cap=effective_daily_cap(snap, first_send_at=first, now=now),
            sent_this_hour=sent_hour,
            hourly_cap=snap.hourly_cap,
            window=s.get("sending.window", {}) or {},
            within_window=within_window(snap, now),
            next_send_at=self._repo.next_scheduled_at(),
            gmail_connected=gmail_connected,
            counts_by_status=self._repo.counts_by_status(),
        )

    def is_suppressed(self, email: str) -> bool:
        return self._suppression.is_suppressed(email)

    def set_global_pause(self, paused: bool) -> None:
        self._settings.apply({"sending.global_paused": paused})
        logger.warning("sending_global_pause_toggled", paused=paused)

    def log_event(
        self, queue_id: uuid.UUID, event_type: EventType, payload: dict[str, object]
    ) -> None:
        """Append an audit event without a state change (used by follow-up scheduling)."""
        self._repo.add_event(queue_id, event_type, payload)

    # -- helpers --------------------------------------------------------------
    def _event(self, row: EmailQueue, event_type: EventType, payload: dict[str, object]) -> None:
        self._repo.add_event(row.id, event_type, payload)

    def _require_contact(self, message: OutreachMessage) -> Contact:
        if message.contact_id is None:
            raise ConflictError("the outreach message is not addressed to a contact")
        contact = self._session.get(Contact, message.contact_id)
        if contact is None or contact.deleted_at is not None:
            raise ConflictError("the contact no longer exists")
        return contact

    def _apply_company_cooldown(self, company_id: uuid.UUID, now: datetime) -> None:
        from datetime import timedelta

        days = int(self._settings.get_value("sending.per_company_cooldown_days") or 7)
        company = self._session.get(Company, company_id)
        if company is not None:
            company.cooldown_until = now + timedelta(days=days)

    def _parent_thread(self, msg: OutreachMessage) -> str | None:
        if not msg.parent_message_id:
            return None
        parent_row = self._session.scalars(
            select(EmailQueue).where(EmailQueue.outreach_message_id == msg.parent_message_id)
        ).first()
        return parent_row.gmail_thread_id if parent_row else None

    def _sync_message_status(
        self, row: EmailQueue, status: MessageStatus, reason: str | None
    ) -> None:
        msg = self._session.get(OutreachMessage, row.outreach_message_id)
        if msg is None:
            return
        if status is MessageStatus.SENT:
            msg.status = MessageStatus.SENT.value
        elif msg.status in (MessageStatus.DRAFT.value, MessageStatus.APPROVED.value):
            msg.status = MessageStatus.REJECTED.value
            msg.reject_reason = reason or "queue cancelled"
        self._session.flush()


_PRIORITY_RANK = {"dream": 10, "high": 30, "normal": 50, "low": 70}


def _priority_for(company: Company | None) -> int:
    if company is None or company.priority is None:
        return 50
    return _PRIORITY_RANK.get(company.priority.value, 50)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _profile(session: Session) -> Profile | None:
    from app.domains.profile.repository import ProfileRepository

    return ProfileRepository(session).get()


def _profile_tz(session: Session) -> str | None:
    profile = _profile(session)
    return profile.sending_timezone if profile else None
