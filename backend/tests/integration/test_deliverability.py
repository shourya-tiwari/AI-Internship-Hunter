"""Deliverability + suppression-enforcement guards (M11, docs/DELIVERABILITY.md)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.crypto import encrypt
from app.domains.email.compliance import ensure_opt_out_footer, has_opt_out
from app.domains.email.dispatcher import run_dispatch
from app.domains.email.enums import QueueStatus
from app.domains.email.oauth_service import OAuthTokenService
from app.domains.email.repository import OAuthTokenRepository
from app.domains.suppression.models import SuppressionReason
from app.domains.suppression.service import SuppressionService
from tests.fakes.gmail import FakeGmailClient
from tests.integration.test_email_dispatcher import _profile, _queued_row


def _connect(session: Session) -> None:
    OAuthTokenRepository(session).upsert(
        access_token=encrypt("access-token"),
        refresh_token=encrypt("refresh-token"),
        scope="https://www.googleapis.com/auth/gmail.send",
        email_address="hire@sending.example",
        expires_at=datetime.now(UTC) + timedelta(hours=2),
    )


# -- opt-out footer -------------------------------------------------------
def test_ensure_opt_out_footer_is_idempotent() -> None:
    with_line = "Hi there.\n\nIf now's not the time, just reply STOP."
    assert ensure_opt_out_footer(with_line) == with_line
    assert has_opt_out(with_line)

    without = "Hi there, quick question about your team."
    out = ensure_opt_out_footer(without)
    assert has_opt_out(out) and out.startswith(without)


async def test_dispatcher_always_sends_an_opt_out_line(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    _queued_row(db_session)  # body is "Hi Robin, ..." - no opt-out
    gmail = FakeGmailClient()

    await run_dispatch(db_session, gmail=gmail, oauth=OAuthTokenService(db_session, client=gmail))

    assert len(gmail.sent) == 1
    assert has_opt_out(gmail.sent[0].body_text)


# -- suppression enforcement --------------------------------------------
async def test_suppressed_recipient_is_cancelled_not_sent(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    row = _queued_row(db_session)
    SuppressionService(db_session).suppress_email(row.to_email, SuppressionReason.COMPLAINT)
    db_session.flush()
    gmail = FakeGmailClient()

    stats = await run_dispatch(
        db_session, gmail=gmail, oauth=OAuthTokenService(db_session, client=gmail)
    )

    assert gmail.sent == []
    assert stats.get("cancelled") == 1
    db_session.refresh(row)
    assert row.status == QueueStatus.CANCELLED.value


async def test_domain_suppression_also_blocks_send(db_session: Session) -> None:
    _connect(db_session)
    _profile(db_session)
    row = _queued_row(db_session)
    SuppressionService(db_session).suppress_domain("vireo.ai", SuppressionReason.MANUAL)
    db_session.flush()
    gmail = FakeGmailClient()

    await run_dispatch(db_session, gmail=gmail, oauth=OAuthTokenService(db_session, client=gmail))

    assert gmail.sent == []
    db_session.refresh(row)
    assert row.status == QueueStatus.CANCELLED.value
