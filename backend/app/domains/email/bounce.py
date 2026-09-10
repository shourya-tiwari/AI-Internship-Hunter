"""Bounce / complaint handling + the rolling bounce-rate auto-pause (M7, ADR-029).

Shared by the dispatcher (a permanent Gmail send failure that looks like a bad
recipient) and by M8's NDR detection. A bounce: marks the contact ``bounced``,
adds the address to the suppression list, cancels that contact's non-terminal
queue rows, and - if the bounce rate over a rolling window crosses the configured
threshold with a large enough sample - trips the global emergency stop.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.events import SENDING_AUTO_PAUSED, DomainEvent, publish
from app.core.logging import get_logger
from app.domains.contacts.enums import EmailStatus
from app.domains.contacts.models import Contact
from app.domains.email.enums import NON_TERMINAL, EventType, QueueStatus
from app.domains.email.models import EmailEvent, EmailQueue
from app.domains.settings.service import SettingsService
from app.domains.suppression.models import SuppressionReason
from app.domains.suppression.service import SuppressionService

logger = get_logger(__name__)


class BounceService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._settings = SettingsService(session)
        self._suppression = SuppressionService(session)

    def record_bounce(
        self, email: str, *, reason: str, complaint: bool = False, source: str = "gmail"
    ) -> None:
        email = email.strip().lower()
        if not email:
            return
        supp_reason = SuppressionReason.COMPLAINT if complaint else SuppressionReason.BOUNCE
        self._suppression.suppress_email(email, supp_reason)

        for contact in self._session.scalars(
            select(Contact).where(Contact.email == email, Contact.deleted_at.is_(None))
        ).all():
            contact.email_status = EmailStatus.BOUNCED

        cancelled = 0
        for row in self._session.scalars(
            select(EmailQueue).where(
                EmailQueue.to_email == email,
                EmailQueue.status.in_([s.value for s in NON_TERMINAL]),
            )
        ).all():
            row.status = QueueStatus.CANCELLED.value
            self._session.add(
                EmailEvent(
                    email_queue_id=row.id,
                    type=EventType.BOUNCED.value,
                    payload={"reason": reason, "complaint": complaint, "source": source},
                )
            )
            cancelled += 1
        self._session.flush()
        logger.warning(
            "email_bounced", email=email, reason=reason, complaint=complaint, cancelled=cancelled
        )
        self.check_bounce_rate()

    def check_bounce_rate(self) -> bool:
        """Trip the global emergency stop when the rolling bounce rate is too high."""
        s = self._settings.get_effective_map()
        if bool(s.get("sending.global_paused")):
            return True
        window_h = int(s.get("sending.bounce_rate_window_hours", 24) or 24)
        min_sample = int(s.get("sending.bounce_rate_min_sample", 10) or 10)
        threshold = float(s.get("sending.bounce_rate_pause_threshold", 0.08) or 0.08)
        since = datetime.now(UTC) - timedelta(hours=window_h)

        sent = self._count_events(EventType.SENT.value, since)
        bounced = self._count_events(EventType.BOUNCED.value, since)
        if sent < min_sample:
            return False
        rate = bounced / sent
        if rate >= threshold:
            self._settings.apply({"sending.global_paused": True})
            logger.warning(
                "sending_auto_paused",
                reason="bounce_rate",
                rate=round(rate, 4),
                bounced=bounced,
                sent=sent,
                threshold=threshold,
            )
            publish(
                DomainEvent(
                    name=SENDING_AUTO_PAUSED,
                    title="Sending auto-paused — bounce rate too high",
                    summary=f"{bounced}/{sent} bounced ({rate * 100:.1f}%) "
                    f"over the last {window_h}h — global send stop engaged",
                    entity_type=None,
                    payload={
                        "reason": "bounce_rate",
                        "rate": round(rate, 4),
                        "bounced": bounced,
                        "sent": sent,
                        "threshold": threshold,
                        "dedup": f"bounce_pause:{datetime.now(UTC):%Y-%m-%dT%H}",
                    },
                ),
                self._session,
            )
            return True
        return False

    def _count_events(self, event_type: str, since: datetime) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(EmailEvent)
                .where(EmailEvent.type == event_type, EmailEvent.occurred_at >= since)
            )
            or 0
        )


_BOUNCE_HINTS = (
    "550",
    "551",
    "553",
    "recipient address rejected",
    "user unknown",
    "does not exist",
    "no such user",
    "mailbox unavailable",
    "address not found",
    "invalid recipient",
)


def looks_like_bounce(error: str) -> bool:
    low = error.lower()
    return any(hint in low for hint in _BOUNCE_HINTS)
