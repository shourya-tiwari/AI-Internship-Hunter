"""Integration tests for the data-retention purge (M11, ADR-034)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.events import INTERNSHIP_DISCOVERED
from app.domains.analytics.models import ActivityEntry
from app.domains.companies.models import Company, CompanySource
from app.domains.contacts.models import Contact
from app.domains.outreach.models import OutreachMessage
from app.domains.suppression.models import SuppressionEntry, SuppressionReason
from app.domains.suppression.service import SuppressionService
from app.pipelines.retention import purge


def _old_activity(session: Session, *, days: int) -> ActivityEntry:
    row = ActivityEntry(
        type=INTERNSHIP_DISCOVERED,
        title="old",
        summary="",
        search="old",
        occurred_at=datetime.now(UTC) - timedelta(days=days),
    )
    session.add(row)
    session.flush()
    return row


def _company(session: Session, name: str) -> Company:
    c = Company(name=name, slug=f"s-{uuid.uuid4().hex[:8]}", status="ready")
    session.add(c)
    session.flush()
    return c


def test_purge_removes_stale_activity_but_keeps_recent(db_session: Session) -> None:
    _old_activity(db_session, days=400)
    _old_activity(db_session, days=5)

    counts = purge(db_session)

    assert counts["activity_log"] == 1
    assert db_session.scalar(select(func.count()).select_from(ActivityEntry)) == 1


def test_dry_run_reports_but_does_not_delete(db_session: Session) -> None:
    _old_activity(db_session, days=400)
    counts = purge(db_session, dry_run=True)
    assert counts["activity_log"] == 1
    assert db_session.scalar(select(func.count()).select_from(ActivityEntry)) == 1


def test_raw_payload_is_nulled_row_is_kept(db_session: Session) -> None:
    company = _company(db_session, "RawCo")
    src = CompanySource(
        company_id=company.id,
        source_key="greenhouse",
        external_id="x",
        raw_payload={"big": "blob"},
        last_seen_at=datetime.now(UTC) - timedelta(days=200),
    )
    db_session.add(src)
    db_session.flush()

    counts = purge(db_session)
    assert counts["raw_payloads_cleared"] == 1
    db_session.refresh(src)
    assert src.raw_payload is None  # blob gone
    assert db_session.get(CompanySource, src.id) is not None  # row kept


def test_unengaged_contacts_are_deleted_and_suppressed(db_session: Session) -> None:
    company = _company(db_session, "OldCo")
    stale = Contact(
        company_id=company.id,
        full_name="Ghost",
        role_category="cto",
        email="ghost@oldco.test",
        email_status="verified",
        created_at=datetime.now(UTC) - timedelta(days=400),
    )
    db_session.add(stale)
    db_session.flush()

    counts = purge(db_session)
    assert counts["unengaged_contacts"] == 1
    assert db_session.get(Contact, stale.id) is None
    assert SuppressionService(db_session).is_suppressed("ghost@oldco.test")


def test_engaged_contact_is_spared(db_session: Session) -> None:
    company = _company(db_session, "EngagedCo")
    contact = Contact(
        company_id=company.id,
        full_name="Active",
        role_category="cto",
        email="active@engaged.test",
        email_status="verified",
        created_at=datetime.now(UTC) - timedelta(days=400),
    )
    db_session.add(contact)
    db_session.flush()
    db_session.add(
        OutreachMessage(
            company_id=company.id,
            contact_id=contact.id,
            type="cold_email",
            channel="email",
            status="sent",
            subject="hi",
            body="hi",
        )
    )
    db_session.flush()

    counts = purge(db_session)
    assert counts["unengaged_contacts"] == 0
    assert db_session.get(Contact, contact.id) is not None


def test_suppression_list_is_never_touched(db_session: Session) -> None:
    SuppressionService(db_session).suppress_email("keep@me.test", SuppressionReason.BOUNCE)
    db_session.flush()
    before = int(db_session.scalar(select(func.count()).select_from(SuppressionEntry)) or 0)

    purge(db_session)

    after = int(db_session.scalar(select(func.count()).select_from(SuppressionEntry)) or 0)
    assert after >= before  # only ever grows (from unengaged-contact suppression)
    assert SuppressionService(db_session).is_suppressed("keep@me.test")
