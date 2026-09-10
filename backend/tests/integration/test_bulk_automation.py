"""Integration tests for Bulk Automation mode + bounce handling (M7)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.email.bounce import BounceService
from app.domains.email.models import EmailEvent, EmailQueue
from app.domains.email.service import EmailQueueService
from app.domains.outreach.models import OutreachMessage
from app.domains.settings.service import SettingsService


def _company(session: Session, **kw: object) -> Company:
    n = session.scalar(select(func.count()).select_from(Company)) or 0
    c = Company(name=f"Co{n}", slug=f"co-{n}", domain=f"co{n}.ai", status="ready")
    for k, v in kw.items():
        setattr(c, k, v)
    session.add(c)
    session.flush()
    return c


def _approved_message(
    session: Session, company: Company, *, email: str, msg_type: str = "cold_email"
) -> OutreachMessage:
    contact = Contact(
        company_id=company.id,
        full_name=f"C {email}",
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
        channel="email",
        status="approved",
        subject="s",
        body="b",
    )
    session.add(msg)
    session.flush()
    return msg


def test_bulk_enqueue_dry_run_previews_without_writing(db_session: Session) -> None:
    for i in range(3):
        _approved_message(db_session, _company(db_session), email=f"a{i}@x.ai")
    result = EmailQueueService(db_session).bulk_enqueue(dry_run=True)
    assert result["selected"] == 3 and result["dry_run"] is True
    preview = result["preview"]
    assert isinstance(preview, list) and len(preview) == 3
    assert db_session.scalar(select(func.count()).select_from(EmailQueue)) == 0


def test_bulk_enqueue_spreads_and_serializes_siblings(db_session: Session) -> None:
    SettingsService(db_session).apply(
        {"sending.window": {"start": "00:00", "end": "23:59", "timezone": "UTC"}}
    )
    co = _company(db_session)
    _approved_message(db_session, co, email="one@co.ai")
    _approved_message(db_session, co, email="two@co.ai")  # same company → serialized
    other = _company(db_session)
    _approved_message(db_session, other, email="three@other.ai")

    result = EmailQueueService(db_session).bulk_enqueue()
    rows = db_session.scalars(select(EmailQueue)).all()
    assert len(rows) == 3
    scheduled = [r for r in rows if r.status == "scheduled"]
    waiting = [r for r in rows if r.status == "waiting_cooldown"]
    # exactly one per company can be scheduled; the co.ai sibling waits
    assert len(scheduled) == 2
    assert len(waiting) == 1 and waiting[0].company_id == co.id
    assert waiting[0].cooldown_reason == "company_serialize"
    assert all(r.mode == "bulk" for r in rows)
    assert result["scheduled"] == 2 and result["deferred"] == 1


def test_queue_count_conserved_across_promotion(db_session: Session) -> None:
    SettingsService(db_session).apply(
        {"sending.window": {"start": "00:00", "end": "23:59", "timezone": "UTC"}}
    )
    co = _company(db_session)
    _approved_message(db_session, co, email="p1@co.ai")
    _approved_message(db_session, co, email="p2@co.ai")
    svc = EmailQueueService(db_session)
    svc.bulk_enqueue()
    total_before = db_session.scalar(select(func.count()).select_from(EmailQueue))

    # simulate the scheduled one being sent → its row terminal, sibling promotable
    scheduled = db_session.scalars(
        select(EmailQueue).where(EmailQueue.status == "scheduled")
    ).first()
    assert scheduled is not None
    scheduled.status = "sent"
    db_session.flush()
    promoted = svc.promote_cooldown_rows()
    assert promoted == 1
    total_after = db_session.scalar(select(func.count()).select_from(EmailQueue))
    assert total_before == total_after  # nothing dropped
    assert (
        db_session.scalar(
            select(func.count()).select_from(EmailQueue).where(EmailQueue.status == "scheduled")
        )
        == 1
    )


def test_bounce_suppresses_cancels_and_marks_contact(db_session: Session) -> None:
    co = _company(db_session)
    msg = _approved_message(db_session, co, email="bad@co.ai")
    EmailQueueService(db_session).enqueue(msg)

    BounceService(db_session).record_bounce("bad@co.ai", reason="550 user unknown")

    row = db_session.scalar(select(EmailQueue).where(EmailQueue.to_email == "bad@co.ai"))
    assert row is not None and row.status == "cancelled"
    contact = db_session.scalar(select(Contact).where(Contact.email == "bad@co.ai"))
    assert contact is not None and contact.email_status == "bounced"
    assert EmailQueueService(db_session).is_suppressed("bad@co.ai")
    types = db_session.scalars(
        select(EmailEvent.type).where(EmailEvent.email_queue_id == row.id)
    ).all()
    assert "bounced" in types


def test_rolling_bounce_rate_trips_global_pause(db_session: Session) -> None:
    SettingsService(db_session).apply(
        {
            "sending.bounce_rate_min_sample": 5,
            "sending.bounce_rate_pause_threshold": 0.2,
        }
    )
    # 8 sends, 2 bounces = 25% > 20%
    for _ in range(8):
        _emit(db_session, "sent")
    for _ in range(2):
        _emit(db_session, "bounced")
    tripped = BounceService(db_session).check_bounce_rate()
    assert tripped is True
    assert SettingsService(db_session).get_value("sending.global_paused") is True


def _emit(session: Session, event_type: str) -> None:
    session.add(EmailEvent(email_queue_id=_dummy_queue(session).id, type=event_type, payload={}))
    session.flush()


def _dummy_queue(session: Session) -> EmailQueue:
    co = _company(session)
    msg = _approved_message(session, co, email=f"d{uuid.uuid4().hex[:6]}@co.ai")
    row = EmailQueue(
        outreach_message_id=msg.id,
        company_id=co.id,
        contact_id=msg.contact_id,
        to_email=msg.subject or "d@co.ai",
        status="sent",
    )
    session.add(row)
    session.flush()
    return row
