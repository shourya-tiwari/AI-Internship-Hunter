"""Notifications use-cases (M9, ADR-031).

``record`` (the event-bus consumer) routes an event to channels via
``settings["notifications.routes"]`` and writes one ``notifications`` row per
channel, rendered, status ``pending``. ``deliver_due`` is the Beat loop: it sends
each due row through the channel adapter and moves it to ``sent`` / ``retrying``
(exponential backoff) / ``failed`` / ``skipped``. Nothing here does network I/O
synchronously with an emitter's transaction.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.events import HIGH_SIGNAL_EVENTS, DomainEvent
from app.core.logging import get_logger
from app.core.pagination import PageParams
from app.core.resilience import CircuitBreaker, CircuitOpenError
from app.core.responses import PageMeta
from app.domains.email.oauth_service import OAuthTokenService
from app.domains.notifications.enums import CHANNELS, NotificationStatus
from app.domains.notifications.models import Notification
from app.domains.notifications.repository import NotificationFilters, NotificationRepository
from app.domains.notifications.schemas import NotificationRead
from app.domains.settings.service import SettingsService
from app.integrations.notify.base import (
    GmailSendCtx,
    NotifyConfigError,
    NotifyPermanentError,
    NotifyTransientError,
    OutgoingNotification,
    build_provider,
)

logger = get_logger(__name__)

_FRONTEND = "http://localhost:3000"
_ENTITY_PATH = {
    "company": "/companies/{id}",
    "thread": "/conversations",
    "email_queue": "/queue",
    "pipeline_run": "/discovery",
    "notification": "/notifications",
}
_DEDUP_WINDOW = timedelta(hours=6)


@dataclass(slots=True)
class RecordResult:
    created: list[uuid.UUID]
    skipped_reason: str | None = None


class NotificationService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = NotificationRepository(session)
        self._settings = SettingsService(session)

    # -- event-bus consumer ------------------------------------------------
    def record(self, event: DomainEvent) -> RecordResult:
        s = self._settings.get_effective_map()
        if not bool(s.get("notifications.enabled", True)):
            return RecordResult([], "notifications_disabled")
        channels = self._route(event.name, s)
        if not channels:
            return RecordResult([], "no_route")

        url = self._url_for(event)
        now = datetime.now(UTC)
        dedup = event.payload.get("dedup") or f"{event.entity_type}:{event.entity_id}"
        created: list[uuid.UUID] = []
        for channel in channels:
            if self._repo.recent_duplicate(
                event_type=event.name,
                channel=channel,
                dedup=str(dedup),
                since=now - _DEDUP_WINDOW,
            ):
                continue
            row = Notification(
                event_type=event.name,
                channel=channel,
                title=event.title or event.name.replace("_", " ").title(),
                body=event.summary or "",
                url=url,
                payload={**event.payload, "dedup": str(dedup)},
                status=NotificationStatus.PENDING.value,
                max_attempts=int(s.get("notifications.max_attempts") or 5),
                next_attempt_at=now,
            )
            self._repo.add(row)
            created.append(row.id)
        logger.info("notifications_recorded", event_name=event.name, channels=len(created))
        return RecordResult(created)

    def _route(self, event_name: str, s: dict[str, Any]) -> list[str]:
        routes = s.get("notifications.routes") or {}
        if isinstance(routes, dict) and event_name in routes:
            explicit = routes[event_name]
            return [c for c in explicit if c in CHANNELS] if isinstance(explicit, list) else []
        default = s.get("notifications.default_channels") or []
        if event_name in HIGH_SIGNAL_EVENTS and isinstance(default, list):
            return [c for c in default if c in CHANNELS]
        return []

    def _url_for(self, event: DomainEvent) -> str | None:
        tmpl = _ENTITY_PATH.get(event.entity_type or "")
        if not tmpl:
            return None
        return _FRONTEND + tmpl.format(id=event.entity_id or "")

    # -- delivery loop (Beat) --------------------------------------------
    async def deliver_due(self, *, limit: int = 50) -> dict[str, int]:
        now = datetime.now(UTC)
        stats = {"sent": 0, "retrying": 0, "failed": 0, "skipped": 0}
        base = int(self._settings.get_value("notifications.retry_base_seconds") or 60)
        gmail_ctx: GmailSendCtx | None = None
        gmail_resolved = False

        for row in self._repo.due(now=now, limit=limit):
            if row.channel == "email" and not gmail_resolved:
                gmail_resolved = True
                gmail_ctx = await self._resolve_gmail(OAuthTokenService(self._session))
            provider = build_provider(row.channel, gmail_ctx=gmail_ctx)
            if not provider.is_configured():
                row.status = NotificationStatus.SKIPPED.value
                row.last_error = "channel not configured"
                stats["skipped"] += 1
                self._session.commit()
                continue
            breaker = CircuitBreaker(f"notify:{row.channel}", fail_max=5, reset_after=120.0)
            try:
                await breaker.call(
                    partial(provider.send, OutgoingNotification(row.title, row.body, row.url)),
                    count_as_failure=NotifyTransientError,
                )
            except CircuitOpenError as exc:
                # upstream is down - leave the row deliverable, try again next tick
                row.last_error = str(exc)[:1000]
                row.next_attempt_at = now + timedelta(seconds=120)
                if row.status == NotificationStatus.PENDING.value:
                    row.status = NotificationStatus.RETRYING.value
                stats["retrying"] += 1
                self._session.commit()
                continue
            except (NotifyPermanentError, NotifyConfigError) as exc:
                row.status = NotificationStatus.FAILED.value
                row.last_error = str(exc)[:1000]
                stats["failed"] += 1
            except NotifyTransientError as exc:
                row.attempts += 1
                row.last_error = str(exc)[:1000]
                if row.attempts >= row.max_attempts:
                    row.status = NotificationStatus.FAILED.value
                    stats["failed"] += 1
                else:
                    row.status = NotificationStatus.RETRYING.value
                    row.next_attempt_at = now + timedelta(
                        seconds=min(base * 2 ** (row.attempts - 1), 3600)
                    )
                    stats["retrying"] += 1
            else:
                row.status = NotificationStatus.SENT.value
                row.sent_at = datetime.now(UTC)
                row.attempts += 1
                row.last_error = None
                stats["sent"] += 1
            self._session.commit()
        return stats

    async def _resolve_gmail(self, oauth: OAuthTokenService) -> GmailSendCtx | None:
        from app.core.errors import DependencyUnavailableError

        s = get_settings()
        try:
            token, sender = await oauth.get_valid_access_token()
        except DependencyUnavailableError:
            return None
        to = s.notify_email_to or sender
        if not (token and to):
            return None
        return GmailSendCtx(access_token=token, from_email=sender or to, to_email=to)

    # -- operator actions ------------------------------------------------
    def list_notifications(
        self, filters: NotificationFilters, params: PageParams
    ) -> tuple[list[NotificationRead], PageMeta]:
        rows, meta = self._repo.list_page(filters, params)
        return [NotificationRead.model_validate(r, from_attributes=True) for r in rows], meta

    def get(self, notification_id: uuid.UUID) -> NotificationRead:
        row = self._repo.get(notification_id)
        if row is None:
            raise NotFoundError(f"no notification with id {notification_id}")
        return NotificationRead.model_validate(row, from_attributes=True)

    def retry(self, notification_id: uuid.UUID) -> NotificationRead:
        row = self._repo.get(notification_id)
        if row is None:
            raise NotFoundError(f"no notification with id {notification_id}")
        row.status = NotificationStatus.PENDING.value
        row.next_attempt_at = datetime.now(UTC)
        row.last_error = None
        self._session.flush()
        return NotificationRead.model_validate(row, from_attributes=True)

    def resend(self, notification_id: uuid.UUID) -> NotificationRead:
        row = self._repo.get(notification_id)
        if row is None:
            raise NotFoundError(f"no notification with id {notification_id}")
        clone = Notification(
            event_type=row.event_type,
            channel=row.channel,
            title=row.title,
            body=row.body,
            url=row.url,
            payload={**row.payload, "dedup": f"resend:{uuid.uuid4()}"},
            status=NotificationStatus.PENDING.value,
            max_attempts=row.max_attempts,
            next_attempt_at=datetime.now(UTC),
        )
        self._repo.add(clone)
        return NotificationRead.model_validate(clone, from_attributes=True)

    async def send_test(self, channel: str) -> tuple[bool, str | None]:

        gmail_ctx = (
            await self._resolve_gmail(OAuthTokenService(self._session))
            if channel == "email"
            else None
        )
        provider = build_provider(channel, gmail_ctx=gmail_ctx)
        if not provider.is_configured():
            return False, "channel not configured"
        try:
            await provider.send(
                OutgoingNotification(
                    "Test notification",
                    "AI Internship Hunter can reach this channel.",
                    _FRONTEND + "/notifications",
                )
            )
        except Exception as exc:
            return False, str(exc)
        return True, None
