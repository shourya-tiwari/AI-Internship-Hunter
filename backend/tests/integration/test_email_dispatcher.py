"""Integration tests for the Beat email dispatcher (M6)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.crypto import encrypt
from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.email.dispatcher import run_dispatch
from app.domains.email.models import EmailEvent, EmailQueue
from app.domains.email.oauth_service import OAuthTokenService
from app.domains.email.repository import OAuthTokenRepository
from app.domains.email.service import EmailQueueService
from app.domains.outreach.models import OutreachMessage
from app.domains.settings.service import SettingsService
from app.domains.suppression.models import SuppressionReason
from app.domains.suppression.service import SuppressionService
from tests.fakes.gmail import FakeGmailClient


def _connect(session: Session, *, expires_in_hours: int = 2) -> None:
    OAuthTokenRepository(session).upsert(
        access_token=encrypt("access-token"),
        refresh_token=encrypt("refresh-token"),
        scope="https://www.googleapis.com/auth/gmail.send",
        email_address="hire@sending.example",
        expires_at=datetime.now(UTC) + timedelta(hours=expires_in_hours),
    )


def _profile(session: Session) -> None:
    from app.domains.profile.repository import ProfileRepository

    p = ProfileRepository(session).get()
    assert p is not None
    p.from_email = "hire@sending.example"
    p.full_name = "Alex Kim"
    p.sending_timezone = "UTC"
    session.flush()


_LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC)


def _queued_row(
    session: Session, *, status: str = "scheduled", max_attempts: int = 5, **company_kw: object
) -> EmailQueue:
    n = session.scalar(select(func.count()).select_from(Company)) or 0
    company = Company(name="Vireo AI", slug=f"vireo-{n}", domain="vireo.ai", status="in_outreach")
    for k, v in company_kw.items():
        setattr(company, k, v)
    session.add(company)
    session.flush()
    contact = Contact(
        company_id=company.id,
        full_name="Robin Vale",
        role_category="cto",
        is_decision_maker=True,
        email="robin@vireo.ai",
        email_status="verified",
    )
    session.add(contact)
    session.flush()
    msg = OutreachMessage(
        company_id=company.id,
        contact_id=contact.id,
        type="cold_email",
        channel="email",
        status="approved",
        subject="Intro",
        body="Hi Robin, ...",
    )
    session.add(msg)
    session.flush()
    row = EmailQueue(
        outreach_message_id=msg.id,
        company_id=company.id,
        contact_id=contact.id,
        to_email="robin@vireo.ai",
        mode="manual",
        status=status,
        max_attempts=max_attempts,
        scheduled_for=_LONG_AGO,
    )
    session.add(row)
    session.flush()
    return row


async def _dispatch(
    session: Session, gmail: FakeGmailClient, *, now: datetime | None = None
) -> dict:
    return await run_dispatch(
        session,
        gmail=gmail,
        oauth=OAuthTokenService(session, client=gmail),
        now=now,
    )


async def test_sends_a_due_row_and_records_the_trail(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    SettingsService(db_session).apply(
        {"sending.window": {"start": "00:00", "end": "23:59", "timezone": "UTC"}}
    )
    row = _queued_row(db_session)
    gmail = FakeGmailClient()

    stats = await _dispatch(db_session, gmail)

    assert stats["sent"] == 1 and len(gmail.sent) == 1
    db_session.refresh(row)
    assert row.status == "sent" and row.gmail_message_id and row.sent_at
    types = [
        e.type
        for e in db_session.scalars(
            select(EmailEvent)
            .where(EmailEvent.email_queue_id == row.id)
            .order_by(EmailEvent.occurred_at)
        )
    ]
    assert "sending" in types and "sent" in types
    company = db_session.get(Company, row.company_id)
    assert company is not None and company.cooldown_until is not None
    msg = db_session.get(OutreachMessage, row.outreach_message_id)
    assert msg is not None and msg.status == "sent"


async def test_global_pause_sends_nothing(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    SettingsService(db_session).apply({"sending.global_paused": True})
    row = _queued_row(db_session)
    gmail = FakeGmailClient()

    stats = await _dispatch(db_session, gmail)
    assert stats == {"skipped": "global_paused"}
    db_session.refresh(row)
    assert row.status == "scheduled" and not gmail.sent


async def test_outside_window_defers_to_cooldown(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    SettingsService(db_session).apply(
        {"sending.window": {"start": "09:00", "end": "17:00", "timezone": "UTC"}}
    )
    row = _queued_row(db_session)
    gmail = FakeGmailClient()

    stats = await _dispatch(db_session, gmail, now=datetime(2026, 9, 10, 3, 0, tzinfo=UTC))
    assert stats.get("deferred") == 1 and not gmail.sent
    db_session.refresh(row)
    assert row.status == "waiting_cooldown" and row.cooldown_reason == "window"


async def test_transient_failure_retries_with_backoff_then_fails(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    SettingsService(db_session).apply(
        {
            "sending.window": {"start": "00:00", "end": "23:59", "timezone": "UTC"},
            "sending.retry_base_seconds": 60,
        }
    )
    row = _queued_row(db_session, max_attempts=2)
    gmail = FakeGmailClient()
    gmail.fail_next = 5  # always fail

    await _dispatch(db_session, gmail)
    db_session.refresh(row)
    assert row.status == "scheduled" and row.attempts == 1
    assert row.scheduled_for and row.scheduled_for > datetime.now(UTC)

    row.scheduled_for = _LONG_AGO
    db_session.flush()
    await _dispatch(db_session, gmail)
    db_session.refresh(row)
    assert row.status == "failed" and row.attempts == 2 and row.last_error


async def test_suppressed_recipient_is_cancelled_before_send(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    SettingsService(db_session).apply(
        {"sending.window": {"start": "00:00", "end": "23:59", "timezone": "UTC"}}
    )
    row = _queued_row(db_session)
    SuppressionService(db_session).suppress_email("robin@vireo.ai", SuppressionReason.MANUAL)
    db_session.flush()
    gmail = FakeGmailClient()

    stats = await _dispatch(db_session, gmail)
    assert stats.get("cancelled") == 1 and not gmail.sent
    db_session.refresh(row)
    assert row.status == "cancelled"


async def test_company_cooldown_defers_the_row(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    SettingsService(db_session).apply(
        {"sending.window": {"start": "00:00", "end": "23:59", "timezone": "UTC"}}
    )
    row = _queued_row(db_session, cooldown_until=datetime.now(UTC) + timedelta(days=3))
    gmail = FakeGmailClient()

    stats = await _dispatch(db_session, gmail)
    assert stats.get("deferred") == 1 and not gmail.sent
    db_session.refresh(row)
    assert row.status == "waiting_cooldown" and row.cooldown_reason == "company_cooldown"


async def test_force_send_bypasses_window(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    SettingsService(db_session).apply(
        {"sending.window": {"start": "09:00", "end": "17:00", "timezone": "UTC"}}
    )
    row = _queued_row(db_session)
    EmailQueueService(db_session).send_now(row.id)
    row.scheduled_for = _LONG_AGO
    db_session.flush()
    gmail = FakeGmailClient()

    stats = await _dispatch(db_session, gmail, now=datetime(2026, 9, 10, 3, 0, tzinfo=UTC))
    assert stats["sent"] == 1
    db_session.refresh(row)
    assert row.status == "sent"


async def test_not_connected_marks_failed(db_session: Session) -> None:
    _profile(db_session)
    SettingsService(db_session).apply(
        {"sending.window": {"start": "00:00", "end": "23:59", "timezone": "UTC"}}
    )
    row = _queued_row(db_session)
    gmail = FakeGmailClient()

    stats = await _dispatch(db_session, gmail)
    assert stats.get("failed") == 1
    db_session.refresh(row)
    assert row.status == "failed" and "not connected" in (row.last_error or "").lower()
