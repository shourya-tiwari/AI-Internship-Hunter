"""Operator dashboard + funnel + activity-series aggregation (M10, ADR-032).

Read-only. One service method per dashboard section; each is a handful of
``COUNT`` / ``date_trunc`` queries over the domain tables - no new denormalised
store, so the numbers always reconcile with the raw tables.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.ai.service import AiLedgerService
from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.email.enums import EventType, QueueStatus
from app.domains.email.models import EmailEvent, EmailQueue
from app.domains.email.policy import SendingSnapshot, within_window
from app.domains.email.repository import EmailQueueRepository, day_start_in_tz
from app.domains.email.service import _profile_tz
from app.domains.jobs.models import Job
from app.domains.notifications.models import Notification
from app.domains.outreach.models import OutreachMessage
from app.domains.research.models import CompanyResearch
from app.domains.settings.service import SettingsService
from app.domains.threads.analytics import OutreachAnalyticsService
from app.domains.threads.enums import ReplyIntent
from app.domains.threads.models import InboundMessage, Thread
from app.pipelines.models import PipelineRun, RunStatus


class AnalyticsService:
    def __init__(self, session: Session) -> None:
        self._s = session

    def _count(self, model: Any, *where: Any) -> int:
        return int(self._s.scalar(select(func.count()).select_from(model).where(*where)) or 0)

    # -- dashboard summary ------------------------------------------------
    def dashboard(self) -> dict[str, Any]:
        settings_map = SettingsService(self._s).get_effective_map()
        snap = SendingSnapshot.from_settings(settings_map, profile_tz=_profile_tz(self._s))
        repo = EmailQueueRepository(self._s)
        now = datetime.now(UTC)

        sent = self._count(EmailEvent, EmailEvent.type == EventType.SENT.value)
        bounced = self._count(EmailEvent, EmailEvent.type == EventType.BOUNCED.value)
        replies = self._count(
            InboundMessage,
            InboundMessage.is_auto_reply.is_(False),
            InboundMessage.intent.not_in((ReplyIntent.BOUNCE.value, ReplyIntent.AUTO_REPLY.value)),
        )
        positive = self._count(Thread, Thread.sentiment.in_(("positive", "interested")))

        return {
            "pipeline": self._pipeline_health(),
            "companies": {
                "total": self._count(Company, Company.deleted_at.is_(None)),
                "discovered": self._count(Company, Company.status == "discovered"),
                "researched": self._count(
                    Company,
                    Company.status.in_(
                        ("researched", "contact_pending", "ready", "in_outreach", "engaged")
                    ),
                ),
                "ready": self._count(Company, Company.status == "ready"),
                "in_outreach": self._count(Company, Company.status == "in_outreach"),
                "engaged": self._count(Company, Company.status == "engaged"),
            },
            "contacts": {
                "total": self._count(Contact, Contact.deleted_at.is_(None)),
                "decision_makers": self._count(
                    Contact, Contact.deleted_at.is_(None), Contact.is_decision_maker.is_(True)
                ),
                "verified_emails": self._count(
                    Contact, Contact.deleted_at.is_(None), Contact.email_status == "verified"
                ),
            },
            "jobs": {
                "total": self._count(Job),
                "internships": self._count(Job, Job.is_internship.is_(True)),
            },
            "outreach": {
                "generated": self._count(OutreachMessage),
                "drafts": self._count(OutreachMessage, OutreachMessage.status == "draft"),
                "approved": self._count(OutreachMessage, OutreachMessage.status == "approved"),
                "sent": self._count(OutreachMessage, OutreachMessage.status == "sent"),
            },
            "emails": {
                "awaiting_approval": self._count(
                    OutreachMessage,
                    OutreachMessage.status == "draft",
                    OutreachMessage.channel == "email",
                ),
                "queued": self._count(
                    EmailQueue,
                    EmailQueue.status.in_(
                        (QueueStatus.SCHEDULED.value, QueueStatus.WAITING_COOLDOWN.value)
                    ),
                ),
                "sending": self._count(EmailQueue, EmailQueue.status == QueueStatus.SENDING.value),
                "sent": sent,
                "failed": self._count(EmailQueue, EmailQueue.status == QueueStatus.FAILED.value),
                "replied": self._count(EmailQueue, EmailQueue.status == QueueStatus.REPLIED.value),
                "bounced": bounced,
            },
            "replies": {
                "total": replies,
                "positive": positive,
                "threads_replied": self._count(Thread, Thread.status == "replied"),
            },
            "interviews": {
                "total": self._count(Thread, Thread.sentiment == "positive"),
            },
            "rates": {
                "positive_reply_rate": round(positive / sent, 4) if sent else 0.0,
                "reply_rate": round(replies / sent, 4) if sent else 0.0,
                "bounce_rate": round(bounced / sent, 4) if sent else 0.0,
            },
            "sending": {
                "global_paused": snap.global_paused,
                "sent_today": repo.sent_today(tz_now_start=day_start_in_tz(now, snap.tz)),
                "sent_this_hour": repo.sent_this_hour(now=now),
                "daily_cap": snap.daily_cap,
                "hourly_cap": snap.hourly_cap,
                "within_window": within_window(snap, now),
                "next_send_at": _next_send.isoformat()
                if (_next_send := repo.next_scheduled_at())
                else None,
            },
            "notifications": self._notification_counts(),
        }

    def _pipeline_health(self) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=7)
        rows = self._s.execute(
            select(PipelineRun.kind, PipelineRun.status, func.count())
            .where(PipelineRun.started_at >= since)
            .group_by(PipelineRun.kind, PipelineRun.status)
        ).all()
        by_kind: dict[str, dict[str, int]] = {}
        for kind, status, count in rows:
            by_kind.setdefault(kind, {})[status] = count
        last = self._s.scalar(select(PipelineRun).order_by(PipelineRun.started_at.desc()).limit(1))
        failed = self._count(
            PipelineRun,
            PipelineRun.started_at >= since,
            PipelineRun.status == RunStatus.FAILED.value,
        )
        return {
            "runs_7d": {k: sum(v.values()) for k, v in by_kind.items()},
            "failed_7d": failed,
            "last_run": {
                "kind": last.kind,
                "status": last.status,
                "at": last.started_at.isoformat(),
            }
            if last
            else None,
        }

    def _notification_counts(self) -> dict[str, int]:
        rows = self._s.execute(
            select(Notification.status, func.count()).group_by(Notification.status)
        ).tuples()
        return {status: int(count) for status, count in rows}

    # -- funnel ---------------------------------------------------------------
    def funnel(self) -> list[dict[str, Any]]:
        sent = self._count(EmailEvent, EmailEvent.type == EventType.SENT.value)
        replies = self._count(
            InboundMessage,
            InboundMessage.is_auto_reply.is_(False),
            InboundMessage.intent.not_in((ReplyIntent.BOUNCE.value, ReplyIntent.AUTO_REPLY.value)),
        )
        stages = [
            ("discovered", self._count(Company, Company.deleted_at.is_(None))),
            (
                "researched",
                self._count(CompanyResearch, CompanyResearch.company_id.is_not(None)),
            ),
            (
                "contacts_found",
                self._count(
                    Contact, Contact.deleted_at.is_(None), Contact.is_decision_maker.is_(True)
                ),
            ),
            (
                "verified_email",
                self._count(
                    Contact, Contact.deleted_at.is_(None), Contact.email_status == "verified"
                ),
            ),
            (
                "outreach_generated",
                self._count(OutreachMessage, OutreachMessage.type == "cold_email"),
            ),
            (
                "queued",
                self._count(EmailQueue),
            ),
            ("sent", sent),
            ("replied", replies),
            (
                "positive",
                self._count(Thread, Thread.sentiment.in_(("positive", "interested"))),
            ),
        ]
        out: list[dict[str, Any]] = []
        prev: int | None = None
        for name, count in stages:
            conv = round(count / prev, 4) if prev else None
            out.append({"stage": name, "count": count, "conversion_from_prev": conv})
            prev = count if count else prev
        return out

    # -- activity series ------------------------------------------------------
    def activity_series(self, *, granularity: str = "day", buckets: int = 30) -> dict[str, Any]:
        unit = {"day": "day", "week": "week", "month": "month"}.get(granularity, "day")
        span = {"day": timedelta(days=buckets), "week": timedelta(weeks=buckets)}.get(
            granularity, timedelta(days=buckets)
        )
        if granularity == "month":
            span = timedelta(days=buckets * 31)
        since = datetime.now(UTC) - span

        def _series(col: Any, where: Any) -> dict[str, int]:
            bucket = func.date_trunc(unit, col)
            rows = self._s.execute(
                select(bucket.label("b"), func.count()).where(where, col >= since).group_by("b")
            ).all()
            return {b.date().isoformat(): int(c) for b, c in rows}

        return {
            "granularity": granularity,
            "companies": _series(Company.created_at, Company.deleted_at.is_(None)),
            "contacts": _series(Contact.created_at, Contact.deleted_at.is_(None)),
            "research": _series(
                CompanyResearch.generated_at, CompanyResearch.company_id.is_not(None)
            ),
            "outreach": _series(OutreachMessage.created_at, OutreachMessage.id.is_not(None)),
            "emails_sent": _series(EmailEvent.occurred_at, EmailEvent.type == EventType.SENT.value),
            "replies": _series(InboundMessage.received_at, InboundMessage.is_auto_reply.is_(False)),
        }

    # -- sub-stats --------------------------------------------------------
    def discovery_stats(self) -> dict[str, Any]:
        by_source = self._s.execute(
            select(Company.first_source_key, func.count())
            .where(Company.deleted_at.is_(None), Company.first_source_key.is_not(None))
            .group_by(Company.first_source_key)
        ).tuples()
        by_priority = self._s.execute(
            select(Company.priority, func.count())
            .where(Company.deleted_at.is_(None))
            .group_by(Company.priority)
        ).tuples()
        return {
            "by_source": {str(k): int(v) for k, v in by_source},
            "by_priority": {str(k): int(v) for k, v in by_priority},
            "with_internships": self._count(
                Company, Company.deleted_at.is_(None), Company.has_internships.is_(True)
            ),
        }

    def research_stats(self) -> dict[str, Any]:
        total = self._count(CompanyResearch, CompanyResearch.company_id.is_not(None))
        cost = self._s.scalar(select(func.coalesce(func.sum(CompanyResearch.cost_usd), 0)))
        conf = self._s.scalar(select(func.avg(CompanyResearch.confidence)))
        return {
            "companies_researched": total,
            "total_cost_usd": round(float(cost or 0), 4),
            "avg_confidence": round(float(conf), 3) if conf is not None else None,
        }

    def queue_stats(self) -> dict[str, Any]:
        by_status = self._s.execute(
            select(EmailQueue.status, func.count()).group_by(EmailQueue.status)
        ).tuples()
        by_mode = self._s.execute(
            select(EmailQueue.mode, func.count()).group_by(EmailQueue.mode)
        ).tuples()
        by_reason = self._s.execute(
            select(EmailQueue.cooldown_reason, func.count())
            .where(EmailQueue.status == QueueStatus.WAITING_COOLDOWN.value)
            .group_by(EmailQueue.cooldown_reason)
        ).tuples()
        return {
            "by_status": {str(k): int(v) for k, v in by_status},
            "by_mode": {str(k): int(v) for k, v in by_mode},
            "waiting_cooldown_by_reason": {str(r): int(c) for r, c in by_reason},
        }

    def gmail_stats(self) -> dict[str, Any]:
        by_event = self._s.execute(
            select(EmailEvent.type, func.count())
            .where(
                EmailEvent.type.in_(
                    (
                        EventType.SENT.value,
                        EventType.SEND_FAILED.value,
                        EventType.RETRY_SCHEDULED.value,
                        EventType.BOUNCED.value,
                    )
                )
            )
            .group_by(EmailEvent.type)
        ).tuples()
        last_sent = self._s.scalar(
            select(func.max(EmailEvent.occurred_at)).where(EmailEvent.type == EventType.SENT.value)
        )
        return {
            "by_event": {str(k): int(v) for k, v in by_event},
            "last_sent_at": last_sent.isoformat() if last_sent else None,
        }

    def ai_stats(self) -> dict[str, Any]:
        return AiLedgerService(self._s).spend_report()

    def outreach_stats(self, *, days: int = 30) -> dict[str, Any]:
        return OutreachAnalyticsService(self._s).report(days=days)
