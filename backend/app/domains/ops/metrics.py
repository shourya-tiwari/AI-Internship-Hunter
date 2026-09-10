"""Operational metrics - Prometheus text exposition + a JSON diagnostics snapshot
(M11, ADR-033).

Read-only aggregation over the live tables (same principle as ``AnalyticsService``).
No ``prometheus_client`` dependency: the exposition format is a handful of lines
and everything here is a gauge.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.resilience import all_breakers
from app.domains.ai.models import LlmCall
from app.domains.email.enums import EventType, QueueStatus
from app.domains.email.models import EmailEvent, EmailQueue
from app.domains.notifications.models import Notification
from app.domains.ops.models import DeadLetterTask
from app.pipelines.models import PipelineRun, RunStatus


class MetricsService:
    def __init__(self, session: Session) -> None:
        self._s = session

    def _count(self, model: Any, *where: Any) -> int:
        return int(self._s.scalar(select(func.count()).select_from(model).where(*where)) or 0)

    def snapshot(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        h1 = now - timedelta(hours=1)
        d1 = now - timedelta(days=1)
        m0 = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        queue_by_status = {
            s.value: self._count(EmailQueue, EmailQueue.status == s.value) for s in QueueStatus
        }
        ai_spend_mtd = float(
            self._s.scalar(
                select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0)).where(
                    LlmCall.created_at >= m0
                )
            )
            or 0.0
        )
        return {
            "queue_depth": queue_by_status,
            "queue_total": sum(queue_by_status.values()),
            "emails_sent_1h": self._count(
                EmailEvent,
                EmailEvent.type == EventType.SENT.value,
                EmailEvent.occurred_at >= h1,
            ),
            "emails_sent_24h": self._count(
                EmailEvent,
                EmailEvent.type == EventType.SENT.value,
                EmailEvent.occurred_at >= d1,
            ),
            "ai_spend_usd_mtd": round(ai_spend_mtd, 4),
            "notifications_failed_24h": self._count(
                Notification,
                Notification.status == "failed",
                Notification.created_at >= d1,
            ),
            "notifications_pending": self._count(
                Notification, Notification.status.in_(("pending", "retrying"))
            ),
            "pipeline_failures_24h": self._count(
                PipelineRun,
                PipelineRun.status == RunStatus.FAILED.value,
                PipelineRun.started_at >= d1,
            ),
            "dead_letter_pending": self._count(DeadLetterTask, DeadLetterTask.status == "pending"),
            "circuit_breakers": [
                {"name": b.name, "state": b.state, "trips": b.trips} for b in all_breakers()
            ],
        }

    def prometheus(self) -> str:
        snap = self.snapshot()
        lines: list[str] = []

        def _g(name: str, value: float, help_text: str, labels: str = "") -> None:
            lines.append(f"# HELP aih_{name} {help_text}")
            lines.append(f"# TYPE aih_{name} gauge")
            lines.append(f"aih_{name}{{{labels}}} {value}" if labels else f"aih_{name} {value}")

        for status_, n in snap["queue_depth"].items():
            lines.append(f'aih_email_queue_depth{{status="{status_}"}} {n}')
        _g("emails_sent_1h", snap["emails_sent_1h"], "emails sent in the last hour")
        _g("emails_sent_24h", snap["emails_sent_24h"], "emails sent in the last 24h")
        _g("ai_spend_usd_mtd", snap["ai_spend_usd_mtd"], "AI spend month-to-date (USD)")
        _g(
            "notifications_failed_24h",
            snap["notifications_failed_24h"],
            "notifications that failed delivery in the last 24h",
        )
        _g(
            "notifications_pending",
            snap["notifications_pending"],
            "notifications awaiting delivery",
        )
        _g(
            "pipeline_failures_24h",
            snap["pipeline_failures_24h"],
            "pipeline runs that ended failed in the last 24h",
        )
        _g("dead_letter_pending", snap["dead_letter_pending"], "unhandled dead-letter tasks")
        for b in snap["circuit_breakers"]:
            open_ = 1 if b["state"] == "open" else 0
            lines.append(f'aih_circuit_open{{name="{b["name"]}"}} {open_}')
        return "\n".join(lines) + "\n"
