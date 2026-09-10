"""Daily / weekly / monthly summary generation (M10, ADR-032).

Idempotent on ``(kind, period_key)`` - re-running the same day upserts the same
row. Aggregates the period's activity from ``activity_log`` + the delivery trail
and renders a short Markdown summary. A n8n cron triggers ``daily-report:run`` at
the tail of the morning workflow; ``followups`` / ``discovery`` etc. are untouched.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.events import (
    EMAIL_SENT,
    ENGINEERING_CONTACT_FOUND,
    INTERNSHIP_DISCOVERED,
    OUTREACH_GENERATED,
    POSITIVE_REPLY,
    QUESTION_REPLY,
    WORK_EMAIL_FOUND,
)
from app.domains.analytics.models import ActivityEntry, Report
from app.domains.analytics.service import AnalyticsService
from app.pipelines.base import RunTracker
from app.pipelines.models import PipelineRun

REPORTING_KIND = "reporting"

_PERIOD = {
    "daily": timedelta(days=1),
    "weekly": timedelta(days=7),
    "monthly": timedelta(days=30),
}


def _period_key(kind: str, ref: date) -> str:
    if kind == "weekly":
        monday = ref - timedelta(days=ref.weekday())
        return monday.isoformat()
    if kind == "monthly":
        return ref.strftime("%Y-%m")
    return ref.isoformat()


def _activity_counts(session: Session, since: datetime) -> dict[str, int]:
    rows = session.execute(
        select(ActivityEntry.type, func.count())
        .where(ActivityEntry.occurred_at >= since)
        .group_by(ActivityEntry.type)
    ).tuples()
    return {str(t): int(c) for t, c in rows}


def _render_md(kind: str, period_key: str, counts: dict[str, int], summary: dict[str, Any]) -> str:
    e = Counter(counts)
    lines = [
        f"# {kind.title()} report — {period_key}",
        "",
        "## Pipeline",
        f"- Internships discovered: **{e[INTERNSHIP_DISCOVERED]}**",
        f"- Engineering contacts found: **{e[ENGINEERING_CONTACT_FOUND]}**",
        f"- Work emails verified: **{e[WORK_EMAIL_FOUND]}**",
        f"- Outreach drafts generated: **{e[OUTREACH_GENERATED]}**",
        "",
        "## Sending",
        f"- Emails sent: **{e[EMAIL_SENT]}**",
        f"- Positive replies: **{e[POSITIVE_REPLY]}**, questions: **{e[QUESTION_REPLY]}**",
        f"- Reply rate to date: **{summary['rates']['reply_rate'] * 100:.1f}%**, "
        f"bounce rate: **{summary['rates']['bounce_rate'] * 100:.1f}%**",
        "",
        "## Totals",
        f"- Companies: {summary['companies']['total']} "
        f"({summary['companies']['ready']} ready, "
        f"{summary['companies']['in_outreach']} in outreach)",
        f"- Verified contacts: {summary['contacts']['verified_emails']}",
        f"- Emails: {summary['emails']['queued']} queued, {summary['emails']['sent']} sent, "
        f"{summary['emails']['replied']} replied",
    ]
    return "\n".join(lines)


def generate_report(session: Session, kind: str, *, ref: date | None = None) -> Report:
    if kind not in _PERIOD:
        raise ValueError(f"unknown report kind {kind!r}")
    ref = ref or datetime.now(UTC).date()
    period_key = _period_key(kind, ref)
    since = datetime.now(UTC) - _PERIOD[kind]

    counts = _activity_counts(session, since)
    summary = AnalyticsService(session).dashboard()
    stats = {"activity": counts, "summary": summary}
    md = _render_md(kind, period_key, counts, summary)

    row = session.scalars(
        select(Report).where(Report.kind == kind, Report.period_key == period_key)
    ).first()
    if row is None:
        row = Report(kind=kind, period_key=period_key)
        session.add(row)
    row.stats = stats
    row.rendered_md = md
    row.updated_at = datetime.now(UTC)
    session.flush()
    return row


def run_reporting(
    session: Session, run: PipelineRun, *, kinds: list[str] | None = None
) -> dict[str, Any]:
    tracker = RunTracker(session, run)
    kinds = kinds or ["daily"]
    generated: list[str] = []
    for kind in kinds:
        with tracker.stage(f"report:{kind}") as outcome:
            report = generate_report(session, kind)
            generated.append(f"{kind}:{report.period_key}")
            outcome.stats.update({"events": sum(report.stats.get("activity", {}).values())})
    stats = {"generated": generated}
    tracker.finalize(stats)
    return stats


def run_reporting_sync(
    session: Session, run: PipelineRun, *, kinds: list[str] | None = None
) -> dict[str, Any]:
    return run_reporting(session, run, kinds=kinds)
