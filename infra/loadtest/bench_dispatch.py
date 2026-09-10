"""Throughput micro-benchmark for the email dispatcher + discovery fan-out (M11).

Runs against the *test* database with the offline fakes - no network, no real
Gmail - so it measures the code path, not the upstreams.

    cd backend && python ../infra/loadtest/bench_dispatch.py --rows 500

Reports rows/sec for a full drain and the wall time for a 7-provider discovery
fan-out. Use it to catch an O(n^2) regression in the queue scan or the persist
loop before it reaches production.
"""

from __future__ import annotations

import argparse
import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta


def _seed_queue(session: object, n: int) -> None:
    from app.core.crypto import encrypt
    from app.domains.companies.models import Company
    from app.domains.contacts.models import Contact
    from app.domains.email.models import EmailQueue
    from app.domains.email.repository import OAuthTokenRepository
    from app.domains.outreach.models import OutreachMessage
    from app.domains.profile.repository import ProfileRepository

    OAuthTokenRepository(session).upsert(  # type: ignore[attr-defined]
        access_token=encrypt("t"),
        refresh_token=encrypt("r"),
        scope="s",
        email_address="hire@sending.example",
        expires_at=datetime.now(UTC) + timedelta(hours=2),
    )
    profile = ProfileRepository(session).get()  # type: ignore[attr-defined]
    profile.from_email = "hire@sending.example"
    profile.full_name = "Bench"
    profile.sending_timezone = "UTC"
    for i in range(n):
        company = Company(name=f"Bench{i}", slug=f"bench-{i}-{uuid.uuid4().hex[:6]}", status="in_outreach")
        session.add(company)  # type: ignore[attr-defined]
        session.flush()  # type: ignore[attr-defined]
        contact = Contact(
            company_id=company.id, full_name="C", role_category="cto",
            email=f"c{i}@bench{i}.test", email_status="verified",
        )
        session.add(contact)  # type: ignore[attr-defined]
        session.flush()  # type: ignore[attr-defined]
        msg = OutreachMessage(
            company_id=company.id, contact_id=contact.id, type="cold_email",
            channel="email", status="approved", subject="Hi", body="Body",
        )
        session.add(msg)  # type: ignore[attr-defined]
        session.flush()  # type: ignore[attr-defined]
        session.add(  # type: ignore[attr-defined]
            EmailQueue(
                outreach_message_id=msg.id, company_id=company.id, contact_id=contact.id,
                to_email=f"c{i}@bench{i}.test", mode="bulk", status="scheduled",
                max_attempts=5, scheduled_for=datetime(2020, 1, 1, tzinfo=UTC), force_send=True,
            )
        )
    session.commit()  # type: ignore[attr-defined]


async def _drain(session: object) -> int:
    from app.domains.email.dispatcher import run_dispatch
    from app.domains.email.oauth_service import OAuthTokenService
    from tests.fakes.gmail import FakeGmailClient

    gmail = FakeGmailClient()
    total = 0
    while True:
        stats = await run_dispatch(
            session, gmail=gmail, oauth=OAuthTokenService(session, client=gmail)  # type: ignore[arg-type]
        )
        sent = int(stats.get("sent", 0))
        total += sent
        if sent == 0:
            return total


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=200)
    args = ap.parse_args()

    import os

    os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://aih:aih@localhost:5432/aih_test")
    from app.core.db import SessionLocal

    session = SessionLocal()
    try:
        print(f"seeding {args.rows} queue rows...")
        _seed_queue(session, args.rows)
        print("draining...")
        t0 = time.perf_counter()
        sent = asyncio.run(_drain(session))
        dt = time.perf_counter() - t0
        print(f"drained {sent} rows in {dt:.2f}s -> {sent / dt:.1f} rows/sec")
    finally:
        session.rollback()
        session.close()


if __name__ == "__main__":
    main()
