"""Integration tests for reply detection + follow-up automation (M8)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.crypto import encrypt
from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.email.models import EmailQueue
from app.domains.email.oauth_service import OAuthTokenService
from app.domains.email.repository import OAuthTokenRepository
from app.domains.outreach.models import OutreachMessage
from app.domains.settings.service import SettingsService
from app.domains.threads.enums import ThreadStatus
from app.domains.threads.models import InboundMessage, Thread
from app.domains.threads.service import OutboundInfo, ThreadService
from app.pipelines.base import new_run
from app.pipelines.followups import FOLLOWUPS_KIND, run_followups
from app.pipelines.models import RunTrigger
from app.pipelines.reply_scan import REPLY_SCAN_KIND, run_reply_scan
from tests.fakes.gmail import FakeGmailClient, inbound

THREAD_GID = "thr-abc"


def _connect(session: Session) -> None:
    OAuthTokenRepository(session).upsert(
        access_token=encrypt("tok"),
        refresh_token=encrypt("refresh"),
        scope="s",
        email_address="hire@sending.example",
        expires_at=datetime.now(UTC) + timedelta(hours=2),
    )


def _sent_thread(
    session: Session, *, gid: str = THREAD_GID, followup_ready: bool = True
) -> tuple[Company, Contact, OutreachMessage, EmailQueue, Thread]:
    n = session.scalar(select(func.count()).select_from(Company)) or 0
    company = Company(
        name=f"Nimbus{n}", slug=f"nimbus-{n}", domain=f"n{n}.ai", status="in_outreach"
    )
    session.add(company)
    session.flush()
    contact = Contact(
        company_id=company.id,
        full_name="Dana Ito",
        role_category="cto",
        is_decision_maker=True,
        email=f"dana{n}@n{n}.ai",
        email_status="verified",
    )
    session.add(contact)
    session.flush()
    cold = OutreachMessage(
        company_id=company.id,
        contact_id=contact.id,
        type="cold_email",
        channel="email",
        status="sent",
        subject="Intro",
        body="Hi Dana, ...",
    )
    session.add(cold)
    session.flush()
    if followup_ready:
        session.add(
            OutreachMessage(
                company_id=company.id,
                contact_id=contact.id,
                type="follow_up_1",
                channel="email",
                status="draft",
                subject="Intro",
                body="Just following up...",
                parent_message_id=cold.id,
            )
        )
    row = EmailQueue(
        outreach_message_id=cold.id,
        company_id=company.id,
        contact_id=contact.id,
        to_email=contact.email,
        status="sent",
        gmail_thread_id=gid,
        sent_at=datetime.now(UTC) - timedelta(days=4),
    )
    session.add(row)
    session.flush()
    thread = ThreadService(session).record_outbound(
        OutboundInfo(
            gmail_thread_id=gid,
            company_id=company.id,
            contact_id=contact.id,
            subject="Intro",
            sent_at=row.sent_at or datetime.now(UTC),
            outreach_message_id=cold.id,
        )
    )
    return company, contact, cold, row, thread


async def _scan(session: Session, fake: FakeGmailClient) -> dict:
    run = new_run(session, kind=REPLY_SCAN_KIND, trigger=RunTrigger.CLI.value)
    return await run_reply_scan(
        session, run, gmail=fake, oauth=OAuthTokenService(session, client=fake)
    )


async def test_genuine_reply_pauses_queue_and_marks_thread(db_session: Session) -> None:
    _connect(db_session)
    company, contact, _cold, row, thread = _sent_thread(db_session)
    # a sibling scheduled row that must get paused
    sib_msg = OutreachMessage(
        company_id=company.id,
        contact_id=contact.id,
        type="follow_up_2",
        channel="email",
        status="approved",
        subject="Intro",
        body="x",
    )
    db_session.add(sib_msg)
    db_session.flush()
    db_session.add(
        EmailQueue(
            outreach_message_id=sib_msg.id,
            company_id=company.id,
            contact_id=contact.id,
            to_email=contact.email,
            status="scheduled",
            gmail_thread_id=THREAD_GID,
            scheduled_for=datetime.now(UTC),
        )
    )
    db_session.flush()

    fake = FakeGmailClient()
    fake.inbox = {"m1": inbound(thread_id=THREAD_GID, body="Interested - let's set up a call!")}

    stats = await _scan(db_session, fake)
    assert stats["genuine_replies"] == 1 and stats["queue_rows_paused"] == 1

    db_session.refresh(thread)
    assert thread.status == "replied" and thread.sentiment == "positive"
    db_session.refresh(row)
    assert row.status == "replied"
    sib = db_session.scalar(select(EmailQueue).where(EmailQueue.outreach_message_id == sib_msg.id))
    assert sib is not None and sib.status == "waiting_cooldown"
    assert sib.cooldown_reason == "reply_pause"


async def test_out_of_office_does_not_pause(db_session: Session) -> None:
    _connect(db_session)
    _company, _contact, _cold, row, thread = _sent_thread(db_session, gid="thr-ooo")
    fake = FakeGmailClient()
    fake.inbox = {
        "m2": inbound(
            thread_id="thr-ooo",
            subject="Automatic reply: Out of office",
            body="I am on leave until next week.",
            headers={"auto-submitted": "auto-replied"},
        )
    }
    stats = await _scan(db_session, fake)
    assert stats["auto_replies"] == 1 and stats["genuine_replies"] == 0
    db_session.refresh(thread)
    assert thread.status == "awaiting_reply"
    db_session.refresh(row)
    assert row.status == "sent"


async def test_ndr_records_bounce_and_closes_thread(db_session: Session) -> None:
    _connect(db_session)
    _company, contact, _cold, _row, thread = _sent_thread(db_session, gid="thr-ndr")
    fake = FakeGmailClient()
    fake.inbox = {
        "m3": inbound(
            thread_id="thr-ndr",
            from_email="mailer-daemon@googlemail.com",
            subject="Delivery Status Notification (Failure)",
            body=f"Your message to {contact.email} was not delivered. 550 user unknown",
            headers={"from": "mailer-daemon@googlemail.com"},
        )
    }
    stats = await _scan(db_session, fake)
    assert stats["bounces"] == 1
    db_session.refresh(thread)
    assert thread.status == "closed" and thread.closed_reason == "bounced"
    db_session.refresh(contact)
    assert contact.email_status == "bounced"


async def test_reply_scan_is_idempotent(db_session: Session) -> None:
    _connect(db_session)
    _sent_thread(db_session, gid="thr-idem")
    fake = FakeGmailClient()
    fake.inbox = {
        "same": inbound(thread_id="thr-idem", body="Sounds good, let's chat.", message_id="same")
    }
    fake.history = ["same"]  # the 2nd scan uses the history branch
    await _scan(db_session, fake)
    stats = await _scan(db_session, fake)
    assert stats["already_seen"] == 1
    assert db_session.scalar(select(func.count()).select_from(InboundMessage)) == 1


async def test_followups_enqueues_due_and_advances_timer(db_session: Session) -> None:
    SettingsService(db_session).apply(
        {"sending.window": {"start": "00:00", "end": "23:59", "timezone": "UTC"}}
    )
    _company, _contact, _cold, _row, thread = _sent_thread(db_session, gid="thr-fu")
    thread.next_followup_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.flush()

    run = new_run(db_session, kind=FOLLOWUPS_KIND, trigger=RunTrigger.CLI.value)
    stats = await run_followups(db_session, run)
    assert stats["followups_queued"] == 1

    db_session.refresh(thread)
    assert thread.followups_sent == 1 and thread.next_followup_at is not None
    fu = db_session.scalar(select(OutreachMessage).where(OutreachMessage.type == "follow_up_1"))
    assert fu is not None and fu.status == "approved"
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(EmailQueue)
            .where(EmailQueue.outreach_message_id == fu.id)
        )
        == 1
    )


async def test_thread_closes_after_max_followups(db_session: Session) -> None:
    _company, _contact, _cold, row, thread = _sent_thread(db_session, gid="thr-close")
    thread.followups_sent = 2
    thread.max_followups = 2
    thread.next_followup_at = None
    thread.last_outbound_at = datetime.now(UTC) - timedelta(days=5)
    db_session.flush()

    run = new_run(db_session, kind=FOLLOWUPS_KIND, trigger=RunTrigger.CLI.value)
    stats = await run_followups(db_session, run)
    assert stats["threads_closed"] == 1
    db_session.refresh(thread)
    assert thread.status == "closed" and thread.closed_reason == "max_followups"
    db_session.refresh(row)
    assert row.status == "closed"


async def test_reply_draft_generated_for_replied_thread(db_session: Session) -> None:
    _company, _contact, _cold, _row, thread = _sent_thread(db_session, gid="thr-draft")
    thread.status = ThreadStatus.REPLIED.value
    db_session.add(
        InboundMessage(
            thread_id=thread.id,
            gmail_message_id="rd1",
            from_email="dana@n.ai",
            subject="Re: Intro",
            body="Yes, interested - what's next?",
            received_at=datetime.now(UTC),
            is_auto_reply=False,
            intent="positive",
        )
    )
    db_session.flush()

    run = new_run(db_session, kind=FOLLOWUPS_KIND, trigger=RunTrigger.CLI.value)
    stats = await run_followups(db_session, run)
    assert stats["reply_drafts"] == 1
    draft = db_session.scalar(select(OutreachMessage).where(OutreachMessage.type == "reply_draft"))
    assert draft is not None and draft.status == "draft"
