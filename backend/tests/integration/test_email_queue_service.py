"""Integration tests for the email_queue state machine (M6, ADR-019)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.email.enums import SendMode
from app.domains.email.models import EmailEvent, EmailQueue
from app.domains.email.service import EmailNotSendableError, EmailQueueService
from app.domains.outreach.models import OutreachMessage
from app.domains.suppression.models import SuppressionReason
from app.domains.suppression.service import SuppressionService


def _message(session: Session, *, msg_type: str = "cold_email", email: str = "e@acme.ai", **c_kw):
    n = session.scalar(select(func.count()).select_from(Company)) or 0
    company = Company(name="Acme", slug=f"acme-{n}", domain=f"acme{n}.ai", status="ready")
    for k, v in c_kw.items():
        setattr(company, k, v)
    session.add(company)
    session.flush()
    contact = Contact(
        company_id=company.id,
        full_name="Dee Ell",
        role_category="cto",
        is_decision_maker=True,
        email=email,
        email_status="verified",
    )
    session.add(contact)
    session.flush()
    msg = OutreachMessage(
        company_id=company.id,
        contact_id=contact.id,
        type=msg_type,
        channel="linkedin" if msg_type == "linkedin_request" else "email",
        status="approved",
        subject="s",
        body="b",
    )
    session.add(msg)
    session.flush()
    return msg


def test_enqueue_creates_a_scheduled_row_with_events(db_session: Session) -> None:
    msg = _message(db_session)
    row = EmailQueueService(db_session).enqueue(msg)
    assert row.status == "scheduled" and row.to_email == "e@acme.ai" and row.mode == "manual"
    events = db_session.scalars(
        select(EmailEvent.type).where(EmailEvent.email_queue_id == row.id)
    ).all()
    assert set(events) == {"queued", "scheduled"}


def test_enqueue_during_company_cooldown_waits(db_session: Session) -> None:
    msg = _message(db_session, cooldown_until=datetime.now(UTC) + timedelta(days=2))
    row = EmailQueueService(db_session).enqueue(msg)
    assert row.status == "waiting_cooldown" and row.cooldown_reason == "company_cooldown"


def test_enqueue_is_idempotent(db_session: Session) -> None:
    msg = _message(db_session)
    svc = EmailQueueService(db_session)
    svc.enqueue(msg)
    with pytest.raises(ConflictError):
        svc.enqueue(msg)
    assert db_session.scalar(select(func.count()).select_from(EmailQueue)) == 1


def test_enqueue_rejects_linkedin_and_suppressed(db_session: Session) -> None:
    svc = EmailQueueService(db_session)
    with pytest.raises(ConflictError):
        svc.enqueue(_message(db_session, msg_type="linkedin_request"))

    SuppressionService(db_session).suppress_email("bad@acme.ai", SuppressionReason.BOUNCE)
    db_session.flush()
    with pytest.raises(ConflictError):
        svc.enqueue(_message(db_session, email="bad@acme.ai"))


def test_cancel_then_reenqueue_reuses_the_row(db_session: Session) -> None:
    msg = _message(db_session)
    svc = EmailQueueService(db_session)
    row = svc.enqueue(msg)
    svc.cancel(row.id, "changed my mind")
    db_session.refresh(row)
    assert row.status == "cancelled"
    again = svc.enqueue(msg)
    assert again.id == row.id and again.status == "scheduled"


def test_send_now_forces_and_clears_cooldown(db_session: Session) -> None:
    msg = _message(db_session, cooldown_until=datetime.now(UTC) + timedelta(days=2))
    svc = EmailQueueService(db_session)
    row = svc.enqueue(msg)
    assert row.status == "waiting_cooldown"
    svc.send_now(row.id)
    db_session.refresh(row)
    assert row.status == "scheduled" and row.force_send is True and row.cooldown_reason is None


def test_reschedule_and_retry(db_session: Session) -> None:
    msg = _message(db_session)
    svc = EmailQueueService(db_session)
    row = svc.enqueue(msg)
    later = datetime.now(UTC) + timedelta(hours=5)
    svc.reschedule(row.id, scheduled_for=later, priority=10)
    db_session.refresh(row)
    assert row.priority == 10 and row.scheduled_for == later

    row.status = "failed"
    row.attempts = 5
    db_session.flush()
    svc.retry(row.id)
    db_session.refresh(row)
    assert row.status == "scheduled" and row.attempts == 0 and row.last_error is None


def test_terminal_rows_reject_transitions(db_session: Session) -> None:
    msg = _message(db_session)
    svc = EmailQueueService(db_session)
    row = svc.enqueue(msg)
    row.status = "sent"
    db_session.flush()
    with pytest.raises(EmailNotSendableError):
        svc.cancel(row.id, None)
    with pytest.raises(EmailNotSendableError):
        svc.send_now(row.id)


def test_global_pause_toggle(db_session: Session) -> None:
    svc = EmailQueueService(db_session)
    svc.set_global_pause(True)
    summary = svc.status_summary(gmail_connected=False)
    assert summary.global_paused is True and summary.gmail_connected is False


def test_enqueue_via_bulk_mode_flag(db_session: Session) -> None:
    row = EmailQueueService(db_session).enqueue(_message(db_session), mode=SendMode.BULK)
    assert row.mode == "bulk"
