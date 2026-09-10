"""Integration tests for smart notifications (M9, ADR-031)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.events import (
    EMAIL_SENT,
    POSITIVE_REPLY,
    WORK_EMAIL_FOUND,
    DomainEvent,
)
from app.domains.notifications import service as notif_service
from app.domains.notifications.models import Notification
from app.domains.notifications.service import NotificationService
from app.domains.settings.service import SettingsService
from app.integrations.notify.base import (
    NotifyPermanentError,
    NotifyTransientError,
    OutgoingNotification,
)


class _FakeProvider:
    def __init__(self, channel: str, *, configured: bool = True, error: Exception | None = None):
        self.channel = channel
        self._configured = configured
        self._error = error
        self.sent: list[OutgoingNotification] = []

    def is_configured(self) -> bool:
        return self._configured

    async def send(self, message: OutgoingNotification) -> None:
        if self._error is not None:
            raise self._error
        self.sent.append(message)


def _patch_provider(monkeypatch: pytest.MonkeyPatch, provider: _FakeProvider) -> None:
    monkeypatch.setattr(notif_service, "build_provider", lambda channel, **_kw: provider)


def test_high_signal_event_routes_to_default_channel(db_session: Session) -> None:
    svc = NotificationService(db_session)
    result = svc.record(
        DomainEvent(
            name=POSITIVE_REPLY,
            title="Positive reply from Acme",
            entity_type="thread",
            entity_id="t1",
            payload={"dedup": "reply:m1"},
        )
    )
    assert len(result.created) == 1
    row = db_session.get(Notification, result.created[0])
    assert row is not None
    assert row.channel == "telegram"
    assert row.status == "pending"
    assert row.event_type == POSITIVE_REPLY


def test_non_high_signal_event_is_not_routed_by_default(db_session: Session) -> None:
    svc = NotificationService(db_session)
    result = svc.record(DomainEvent(name=EMAIL_SENT, payload={"dedup": "email_sent:q1"}))
    assert result.created == []
    assert result.skipped_reason == "no_route"


def test_explicit_route_matrix_overrides_default(db_session: Session) -> None:
    SettingsService(db_session).apply(
        {"notifications.routes": {EMAIL_SENT: ["discord", "telegram"]}}
    )
    result = NotificationService(db_session).record(
        DomainEvent(name=EMAIL_SENT, payload={"dedup": "email_sent:q2"})
    )
    channels = {
        db_session.get(Notification, nid).channel  # type: ignore[union-attr]
        for nid in result.created
    }
    assert channels == {"discord", "telegram"}


def test_duplicate_event_within_window_is_deduped(db_session: Session) -> None:
    svc = NotificationService(db_session)
    ev = DomainEvent(name=WORK_EMAIL_FOUND, entity_type="company", entity_id="c1")
    first = svc.record(ev)
    second = svc.record(ev)
    assert len(first.created) == 1
    assert second.created == []


def test_notifications_disabled_short_circuits(db_session: Session) -> None:
    SettingsService(db_session).apply({"notifications.enabled": False})
    result = NotificationService(db_session).record(
        DomainEvent(name=POSITIVE_REPLY, payload={"dedup": "x"})
    )
    assert result.skipped_reason == "notifications_disabled"


async def test_deliver_due_sends_and_marks_sent(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _FakeProvider("telegram")
    _patch_provider(monkeypatch, fake)
    svc = NotificationService(db_session)
    svc.record(DomainEvent(name=POSITIVE_REPLY, payload={"dedup": "reply:d1"}))

    stats = await svc.deliver_due()

    assert stats["sent"] == 1
    assert len(fake.sent) == 1
    row = db_session.scalars(select(Notification)).first()
    assert row is not None and row.status == "sent" and row.sent_at is not None


async def test_unconfigured_channel_is_skipped(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_provider(monkeypatch, _FakeProvider("telegram", configured=False))
    svc = NotificationService(db_session)
    svc.record(DomainEvent(name=POSITIVE_REPLY, payload={"dedup": "reply:d2"}))

    stats = await svc.deliver_due()

    assert stats["skipped"] == 1
    row = db_session.scalars(select(Notification)).first()
    assert row is not None and row.status == "skipped"


async def test_transient_error_retries_with_backoff_then_fails(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_provider(
        monkeypatch,
        _FakeProvider("telegram", error=NotifyTransientError("429 slow down")),
    )
    SettingsService(db_session).apply(
        {"notifications.max_attempts": 2, "notifications.retry_base_seconds": 30}
    )
    svc = NotificationService(db_session)
    svc.record(DomainEvent(name=POSITIVE_REPLY, payload={"dedup": "reply:d3"}))

    first = await svc.deliver_due()
    assert first["retrying"] == 1
    row = db_session.scalars(select(Notification)).first()
    assert row is not None and row.status == "retrying" and row.attempts == 1
    assert row.next_attempt_at is not None and row.next_attempt_at > datetime.now(UTC)

    # force it due again and drain to exhaustion
    row.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.flush()
    second = await svc.deliver_due()
    assert second["failed"] == 1
    db_session.refresh(row)
    assert row.status == "failed"


async def test_permanent_error_fails_immediately(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_provider(
        monkeypatch, _FakeProvider("telegram", error=NotifyPermanentError("400 bad chat"))
    )
    svc = NotificationService(db_session)
    svc.record(DomainEvent(name=POSITIVE_REPLY, payload={"dedup": "reply:d4"}))
    stats = await svc.deliver_due()
    assert stats["failed"] == 1


def test_retry_and_resend_endpoints(
    client, owner_headers: dict[str, str], db_session: Session
) -> None:
    row = Notification(
        event_type=POSITIVE_REPLY,
        channel="telegram",
        title="t",
        body="b",
        payload={"dedup": "reply:api1"},
        status="failed",
        attempts=3,
        max_attempts=5,
    )
    db_session.add(row)
    db_session.flush()

    retried = client.post(f"/api/v1/notifications/{row.id}/retry", headers=owner_headers)
    assert retried.status_code == 200, retried.text
    assert retried.json()["data"]["status"] == "pending"

    resent = client.post(f"/api/v1/notifications/{row.id}/resend", headers=owner_headers)
    assert resent.status_code == 200, resent.text
    assert resent.json()["data"]["status"] == "pending"
    assert resent.json()["data"]["id"] != str(row.id)

    total = db_session.scalar(select(func.count()).select_from(Notification))
    assert total == 2


def test_list_notifications_filters(
    client, owner_headers: dict[str, str], db_session: Session
) -> None:
    db_session.add_all(
        [
            Notification(
                event_type=POSITIVE_REPLY,
                channel="telegram",
                title="a",
                body="",
                payload={},
                status="sent",
            ),
            Notification(
                event_type=EMAIL_SENT,
                channel="discord",
                title="b",
                body="",
                payload={},
                status="pending",
            ),
        ]
    )
    db_session.flush()

    resp = client.get("/api/v1/notifications", params={"status": "sent"}, headers=owner_headers)
    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) == 1 and items[0]["event_type"] == POSITIVE_REPLY


def test_test_notification_endpoint(
    client, owner_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_provider(monkeypatch, _FakeProvider("discord"))
    resp = client.post(
        "/api/v1/notifications:test", json={"channel": "discord"}, headers=owner_headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {"channel": "discord", "delivered": True, "error": None}
