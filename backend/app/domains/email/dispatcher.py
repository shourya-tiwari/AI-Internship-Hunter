"""The email-queue dispatcher (Beat-owned safety loop, ADR-007 / ADR-028).

Not an n8n pipeline stage - Celery Beat drives this every few minutes so sending
survives n8n downtime. The ordering is deliberate:

    global pause -> caps + window -> promote cleared cooldowns -> per row:
      lock (FOR UPDATE SKIP LOCKED) -> re-check pause/caps/window/cooldown ->
      suppression re-check -> scheduled->sending (commit) -> Gmail send ->
      sent | retry(backoff) | failed

The ``sending`` row is committed *before* the Gmail call, so a crash leaves an
auditable in-flight row rather than a silent gap, and the unique
``outreach_message_id`` + the row lock make a redelivered task a no-op.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from functools import partial

from sqlalchemy.orm import Session

from app.core.errors import DependencyUnavailableError
from app.core.logging import get_logger
from app.core.resilience import CircuitBreaker, CircuitOpenError
from app.domains.companies.models import Company
from app.domains.email.bounce import BounceService, looks_like_bounce
from app.domains.email.compliance import ensure_opt_out_footer
from app.domains.email.models import EmailQueue
from app.domains.email.oauth_service import OAuthTokenService
from app.domains.email.policy import SendingSnapshot, evaluate
from app.domains.email.repository import EmailQueueRepository, day_start_in_tz
from app.domains.email.service import EmailQueueService, SendContext, _profile_tz
from app.domains.settings.service import SettingsService
from app.integrations.gmail.base import (
    Attachment,
    GmailClient,
    GmailPermanentError,
    GmailTransientError,
    OutgoingEmail,
    build_gmail_client,
)
from app.integrations.storage.base import ResumeStorage, build_storage

logger = get_logger(__name__)

_BATCH = 25


async def run_dispatch(
    session: Session,
    *,
    gmail: GmailClient | None = None,
    oauth: OAuthTokenService | None = None,
    storage: ResumeStorage | None = None,
    now: datetime | None = None,
) -> dict[str, int | str]:
    now = now or datetime.now(UTC)
    gmail = gmail or build_gmail_client()
    oauth = oauth or OAuthTokenService(session, client=gmail)
    storage = storage or build_storage()
    svc = EmailQueueService(session)
    repo = EmailQueueRepository(session)
    settings_map = SettingsService(session).get_effective_map()
    snap = SendingSnapshot.from_settings(settings_map, profile_tz=_profile_tz(session))
    stats: Counter[str] = Counter()

    if snap.global_paused:
        logger.info("dispatch_skipped_global_pause")
        return {"skipped": "global_paused"}

    stats["promoted"] += svc.promote_cooldown_rows(now=now)
    session.commit()

    sent_today = repo.sent_today(tz_now_start=day_start_in_tz(now, snap.tz))
    sent_hour = repo.sent_this_hour(now=now)
    first_send = repo.first_send_at()

    access_token: str | None = None
    sender_email: str | None = None

    for row in repo.due_rows_locked(now=now, limit=_BATCH):
        decision = evaluate(
            snap,
            sent_today=sent_today,
            sent_this_hour=sent_hour,
            first_send_at=first_send,
            now=now,
            force=row.force_send,
        )
        if not decision.may_send:
            if decision.reason == "global_paused":
                break
            svc.defer_to_cooldown(row, decision.reason, decision.retry_at)
            stats["deferred"] += 1
            session.commit()
            continue

        if _company_cooling(session, row, now):
            svc.defer_to_cooldown(row, "company_cooldown", _cooldown_until(session, row))
            stats["deferred"] += 1
            session.commit()
            continue

        if svc.is_suppressed(row.to_email):
            svc.cancel_suppressed(row)
            stats["cancelled"] += 1
            session.commit()
            continue

        ctx = svc.to_send_context(row)
        if ctx is None or not (ctx.from_email or sender_email):
            svc.mark_failed(row, "no sender address on profile / message missing", permanent=True)
            stats["failed"] += 1
            session.commit()
            continue

        svc.mark_sending(row)
        session.commit()  # in-flight row is durable before the network call

        breaker = CircuitBreaker("gmail:send", fail_max=4, reset_after=120.0)
        try:
            if access_token is None:
                access_token, sender_email = await oauth.get_valid_access_token()
            result = await breaker.call(
                partial(gmail.send, access_token, _build_email(ctx, sender_email, storage)),
                count_as_failure=GmailTransientError,
            )
        except CircuitOpenError as exc:
            # Gmail looks down - reschedule this row and stop the batch.
            svc.mark_failed(row, str(exc), permanent=False)
            stats["failed"] += 1
            session.commit()
            logger.warning("dispatch_stopped_circuit_open")
            break
        except (GmailPermanentError, DependencyUnavailableError) as exc:
            if isinstance(exc, GmailPermanentError) and looks_like_bounce(str(exc)):
                BounceService(session).record_bounce(
                    row.to_email, reason=str(exc), source="send_failure"
                )
                stats["bounced"] += 1
            else:
                svc.mark_failed(row, str(exc), permanent=True)
                stats["failed"] += 1
            session.commit()
            continue
        except GmailTransientError as exc:
            svc.mark_failed(row, str(exc), permanent=False)
            stats["failed"] += 1
            session.commit()
            continue

        svc.mark_sent(
            row,
            gmail_message_id=result.gmail_message_id,
            gmail_thread_id=result.gmail_thread_id,
        )
        _record_thread(session, row, ctx.subject)
        session.commit()
        stats["sent"] += 1
        sent_today += 1
        sent_hour += 1
        first_send = first_send or now

    return dict(stats)


def _build_email(
    ctx: SendContext, sender_email: str | None, storage: ResumeStorage
) -> OutgoingEmail:
    attachments: list[Attachment] = []
    if ctx.resume_storage_path:
        try:
            data = storage.read(ctx.resume_storage_path)
        except OSError as exc:
            logger.warning("resume_read_failed", path=ctx.resume_storage_path, error=str(exc))
        else:
            attachments.append(
                Attachment(filename=ctx.resume_filename or "resume.pdf", content=data)
            )
    return OutgoingEmail(
        to_email=ctx.to_email,
        subject=ctx.subject,
        body_text=ensure_opt_out_footer(ctx.body),
        from_email=ctx.from_email or sender_email or "",
        from_name=ctx.from_name,
        attachments=attachments,
        thread_id=ctx.thread_id,
    )


def _record_thread(session: Session, row: EmailQueue, subject: str) -> None:
    """Upsert the conversation thread + arm the first follow-up timer (M8)."""
    from app.domains.outreach.models import OutreachMessage
    from app.domains.threads.service import OutboundInfo, ThreadService

    if not row.gmail_thread_id or row.sent_at is None:
        return
    msg = session.get(OutreachMessage, row.outreach_message_id)
    ThreadService(session).record_outbound(
        OutboundInfo(
            gmail_thread_id=row.gmail_thread_id,
            company_id=row.company_id,
            contact_id=row.contact_id,
            subject=subject,
            sent_at=row.sent_at,
            outreach_message_id=row.outreach_message_id,
            is_followup=bool(msg and msg.type in ("follow_up_1", "follow_up_2")),
        )
    )


def _company_cooling(session: Session, row: EmailQueue, now: datetime) -> bool:
    if row.force_send:
        return False
    company = session.get(Company, row.company_id)
    if company is None:
        return False
    cu = _aware(company.cooldown_until)
    return bool(company.queue_paused or (cu is not None and cu > now))


def _cooldown_until(session: Session, row: EmailQueue) -> datetime | None:
    company = session.get(Company, row.company_id)
    return _aware(company.cooldown_until) if company is not None else None


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
