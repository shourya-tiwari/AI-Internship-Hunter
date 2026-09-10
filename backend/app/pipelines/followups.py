"""The follow-ups stage (M8, ADR-030).

Runs right after ``reply-scan``. Three jobs, all idempotent:

1. Draft a reply for any ``replied`` thread that doesn't have one yet.
2. For each ``awaiting_reply`` thread whose ``next_followup_at`` has come and that
   is under ``followups.max``: take the pre-generated ``follow_up_{n}`` draft
   (generate it if M5 didn't), auto-approve + enqueue it (bulk/manual per company
   mode), and advance the timer.
3. Close threads that exhausted their follow-ups with no reply.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.events import FOLLOWUP_DUE, DomainEvent, publish
from app.core.logging import get_logger
from app.domains.companies.models import Company
from app.domains.email.enums import EventType, QueueStatus
from app.domains.email.models import EmailQueue
from app.domains.email.service import EmailQueueService
from app.domains.outreach.enums import MessageStatus, OutreachType
from app.domains.outreach.models import OutreachMessage
from app.domains.settings.service import SettingsService
from app.domains.threads.enums import ThreadStatus
from app.domains.threads.models import Thread
from app.domains.threads.repository import ThreadRepository
from app.pipelines.base import RunTracker
from app.pipelines.models import PipelineRun
from app.pipelines.outreach_gen import generate_followup, generate_reply_draft

logger = get_logger(__name__)

FOLLOWUPS_KIND = "followups"


async def run_followups(session: Session, run: PipelineRun) -> dict[str, object]:
    tracker = RunTracker(session, run)
    repo = ThreadRepository(session)
    queue_svc = EmailQueueService(session)
    s = SettingsService(session).get_effective_map()
    enabled = bool(s.get("followups.enabled", True))
    gap2 = int(s.get("followups.gap_days_2", 5) or 5)
    grace = int(s.get("followups.close_grace_days", 2) or 2)
    now = datetime.now(UTC)
    totals: Counter[str] = Counter()

    # 1. reply drafts for genuine replies without one
    for thread in session.scalars(
        select(Thread).where(Thread.status == ThreadStatus.REPLIED.value)
    ).all():
        tracker.ensure_not_cancelled()
        if _has_reply_draft(session, thread):
            continue
        try:
            drafted = await generate_reply_draft(session, thread.id)
        except Exception as exc:  # a bad draft must not sink the sweep
            logger.warning("reply_draft_failed", thread_id=str(thread.id), error=str(exc))
            totals["reply_draft_failed"] += 1
            continue
        if drafted is not None:
            totals["reply_drafts"] += 1

    # 2. schedule due follow-ups
    if enabled:
        for thread in repo.followups_due(now=now):
            tracker.ensure_not_cancelled()
            with tracker.stage(f"followup:{thread.id}") as outcome:
                n = thread.followups_sent + 1
                msg = await _followup_message(session, thread, n)
                if msg is None:
                    outcome.errors.append("no cold email / follow-up could not be prepared")
                    continue
                msg.status = MessageStatus.APPROVED.value
                session.flush()
                try:
                    row = queue_svc.enqueue(msg)
                except Exception as exc:  # suppressed / already queued
                    outcome.errors.append(f"enqueue: {exc}")
                    continue
                queue_svc.log_event(
                    row.id,
                    EventType.FOLLOWUP_QUEUED,
                    {"followup_number": n, "thread_id": str(thread.id)},
                )
                thread.followups_sent = n
                thread.next_followup_at = (
                    now + timedelta(days=gap2) if n < thread.max_followups else None
                )
                session.flush()
                totals["followups_queued"] += 1
                outcome.stats.update({"followup_number": n})
                company = session.get(Company, thread.company_id)
                publish(
                    DomainEvent(
                        name=FOLLOWUP_DUE,
                        title=f"Follow-up #{n} queued for {company.name if company else 'company'}",
                        summary=(thread.subject or "")[:200],
                        entity_type="thread",
                        entity_id=str(thread.id),
                        payload={
                            "company": company.name if company else None,
                            "followup_number": n,
                            "dedup": f"followup_due:{thread.id}:{n}",
                        },
                    ),
                    session,
                )

    # 3. close exhausted threads
    for thread in repo.closeable(before=now - timedelta(days=grace)):
        tracker.ensure_not_cancelled()
        thread.status = ThreadStatus.CLOSED.value
        thread.closed_reason = "max_followups"
        _close_cold_row(session, queue_svc, thread)
        session.flush()
        totals["threads_closed"] += 1

    stats: dict[str, object] = {
        "reply_drafts": totals["reply_drafts"],
        "followups_queued": totals["followups_queued"],
        "threads_closed": totals["threads_closed"],
        "reply_draft_failed": totals["reply_draft_failed"],
    }
    tracker.finalize(stats)
    return stats


def _has_reply_draft(session: Session, thread: Thread) -> bool:
    return bool(
        session.scalar(
            select(OutreachMessage.id).where(
                OutreachMessage.company_id == thread.company_id,
                OutreachMessage.contact_id == thread.contact_id,
                OutreachMessage.type == OutreachType.REPLY_DRAFT.value,
            )
        )
    )


async def _followup_message(session: Session, thread: Thread, n: int) -> OutreachMessage | None:
    cold = session.scalars(
        select(OutreachMessage)
        .where(
            OutreachMessage.company_id == thread.company_id,
            OutreachMessage.contact_id == thread.contact_id,
            OutreachMessage.type == OutreachType.COLD_EMAIL.value,
        )
        .order_by(OutreachMessage.created_at)
    ).first()
    if cold is None:
        return None
    fu_type = OutreachType.FOLLOW_UP_1.value if n == 1 else OutreachType.FOLLOW_UP_2.value
    existing = session.scalars(
        select(OutreachMessage)
        .where(
            OutreachMessage.company_id == thread.company_id,
            OutreachMessage.contact_id == thread.contact_id,
            OutreachMessage.type == fu_type,
            OutreachMessage.status.in_((MessageStatus.DRAFT.value, MessageStatus.APPROVED.value)),
        )
        .order_by(OutreachMessage.created_at.desc())
    ).first()
    if existing is not None:
        return existing
    try:
        return await generate_followup(session, cold.id, n)
    except Exception as exc:
        logger.warning("followup_generate_failed", thread_id=str(thread.id), error=str(exc))
        return None


def _close_cold_row(session: Session, queue_svc: EmailQueueService, thread: Thread) -> None:
    for row in session.scalars(
        select(EmailQueue).where(
            EmailQueue.gmail_thread_id == thread.gmail_thread_id,
            EmailQueue.status == QueueStatus.SENT.value,
        )
    ).all():
        queue_svc.mark_closed(row, "max_followups")


def run_followups_sync(session: Session, run: PipelineRun) -> dict[str, object]:
    return asyncio.run(run_followups(session, run))
