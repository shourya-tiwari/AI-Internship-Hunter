"""Basic outreach analytics (M8).

Aggregates the delivery audit trail (``email_events``) and the conversation state
(``threads`` / ``inbound_messages``) into the headline funnel numbers. The rich
weekly rollup + dashboard live in M10.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.email.enums import EventType
from app.domains.email.models import EmailEvent
from app.domains.threads.enums import ReplyIntent
from app.domains.threads.models import InboundMessage, Thread


class OutreachAnalyticsService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def report(self, *, days: int = 30) -> dict[str, object]:
        since = datetime.now(UTC) - timedelta(days=days)
        sent = self._events(EventType.SENT.value, since)
        bounced = self._events(EventType.BOUNCED.value, since)
        followups = self._events(EventType.FOLLOWUP_QUEUED.value, since)
        replies = int(
            self._session.scalar(
                select(func.count())
                .select_from(InboundMessage)
                .where(
                    InboundMessage.received_at >= since,
                    InboundMessage.is_auto_reply.is_(False),
                    InboundMessage.intent.not_in(
                        (ReplyIntent.BOUNCE.value, ReplyIntent.AUTO_REPLY.value)
                    ),
                )
            )
            or 0
        )
        threads_replied = int(
            self._session.scalar(
                select(func.count())
                .select_from(Thread)
                .where(Thread.status == "replied", Thread.updated_at >= since)
            )
            or 0
        )
        delivered = max(sent - bounced, 0)
        return {
            "period_days": days,
            "sent": sent,
            "delivered": delivered,
            "bounced": bounced,
            "replies": replies,
            "threads_replied": threads_replied,
            "followups_sent": followups,
            "reply_rate": round(threads_replied / sent, 4) if sent else 0.0,
            "bounce_rate": round(bounced / sent, 4) if sent else 0.0,
            "follow_up_rate": round(followups / sent, 4) if sent else 0.0,
            "by_day": self._by_day(since),
        }

    def _events(self, event_type: str, since: datetime) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(EmailEvent)
                .where(EmailEvent.type == event_type, EmailEvent.occurred_at >= since)
            )
            or 0
        )

    def _by_day(self, since: datetime) -> list[dict[str, object]]:
        day = func.date_trunc("day", EmailEvent.occurred_at)
        rows = self._session.execute(
            select(day.label("d"), EmailEvent.type, func.count())
            .where(
                EmailEvent.occurred_at >= since,
                EmailEvent.type.in_(
                    (EventType.SENT.value, EventType.BOUNCED.value, EventType.REPLIED.value)
                ),
            )
            .group_by("d", EmailEvent.type)
            .order_by("d")
        ).all()
        by_day: dict[str, dict[str, int]] = {}
        for d, etype, count in rows:
            key = d.date().isoformat()
            by_day.setdefault(key, {"sent": 0, "bounced": 0, "replied": 0})[etype] = count
        return [{"date": k, **v} for k, v in sorted(by_day.items())]
