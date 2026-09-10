"""In-process domain-event bus (ADR-031).

Deferred since ADR-022 "until its first consumer" - M9 is that consumer. Emitters
call :func:`publish` from inside a service method that already owns a ``Session``;
handlers run **synchronously in the same transaction** so a `notifications` row (or
an `activity_log` row) commits atomically with the business change. Delivery over
the network is a separate Beat loop, so a slow webhook never blocks or rolls back
the emitter.

Handlers must not raise - the bus catches, logs, and moves on, so one broken
consumer cannot break an unrelated write.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger

logger = get_logger(__name__)


# -- event vocabulary ------------------------------------------------------- #

INTERNSHIP_DISCOVERED = "internship_discovered"
ENGINEERING_CONTACT_FOUND = "engineering_contact_found"
WORK_EMAIL_FOUND = "work_email_found"
OUTREACH_GENERATED = "outreach_generated"
EMAIL_SENT = "email_sent"
POSITIVE_REPLY = "positive_reply"
QUESTION_REPLY = "question_reply"
REJECTION_REPLY = "rejection_reply"
REFERRAL_REPLY = "referral_reply"
FOLLOWUP_DUE = "followup_due"
QUEUE_PAUSED_BY_REPLY = "queue_paused_by_reply"
SENDING_AUTO_PAUSED = "sending_auto_paused"
INTERVIEW_SCHEDULED = "interview_scheduled"
PIPELINE_FAILED = "pipeline_failed"

ALL_EVENTS: tuple[str, ...] = (
    INTERNSHIP_DISCOVERED,
    ENGINEERING_CONTACT_FOUND,
    WORK_EMAIL_FOUND,
    OUTREACH_GENERATED,
    EMAIL_SENT,
    POSITIVE_REPLY,
    QUESTION_REPLY,
    REJECTION_REPLY,
    REFERRAL_REPLY,
    FOLLOWUP_DUE,
    QUEUE_PAUSED_BY_REPLY,
    SENDING_AUTO_PAUSED,
    INTERVIEW_SCHEDULED,
    PIPELINE_FAILED,
)

#: events that warrant a push notification by default when the operator hasn't
#: set an explicit route (``settings["notifications.routes"]``).
HIGH_SIGNAL_EVENTS: frozenset[str] = frozenset(
    {
        POSITIVE_REPLY,
        QUESTION_REPLY,
        REFERRAL_REPLY,
        INTERVIEW_SCHEDULED,
        QUEUE_PAUSED_BY_REPLY,
        SENDING_AUTO_PAUSED,
        PIPELINE_FAILED,
        WORK_EMAIL_FOUND,
    }
)


@dataclass(slots=True)
class DomainEvent:
    name: str
    payload: dict[str, Any] = field(default_factory=dict)
    #: human-readable one-liners for the notification + activity feed
    title: str = ""
    summary: str = ""
    entity_type: str | None = None
    entity_id: str | None = None
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))


Handler = Callable[[DomainEvent, Session], None]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = {}

    def subscribe(self, name: str, handler: Handler) -> None:
        """``name`` may be a concrete event name or ``"*"`` for every event."""
        self._handlers.setdefault(name, []).append(handler)

    def clear(self) -> None:
        self._handlers.clear()

    def publish(self, event: DomainEvent, session: Session) -> None:
        for name in (event.name, "*"):
            for handler in self._handlers.get(name, ()):
                try:
                    handler(event, session)
                except Exception:  # a broken consumer must not break the emitter
                    logger.exception("event_handler_failed", event_name=event.name)


#: the process-wide bus. Consumers are registered in ``app.wiring``.
bus = EventBus()


def publish(event: DomainEvent, session: Session) -> None:
    bus.publish(event, session)
