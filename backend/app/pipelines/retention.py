"""Data-retention / purge stage (M11, ADR-034).

Runs nightly (n8n ``40-retention`` or the Beat fallback). All windows come from
``settings["retention.*"]`` so the operator can tune them without a deploy.
Everything here is a bounded ``DELETE`` / ``UPDATE`` over one table:

* ``activity_log``            older than ``retention.activity_log_days``
* ``llm_calls``               older than ``retention.llm_calls_days`` (cost totals
  are already promoted onto ``company_research`` / ``reports``)
* ``company_sources.raw_payload``  nulled when ``last_seen_at`` is older than
  ``retention.raw_payload_days`` (keep the row + provenance, drop the bulky blob)
* ``pipeline_runs`` (+ cascaded ``stage_runs``) older than
  ``retention.pipeline_run_days``
* ``notifications`` in a terminal state older than ``retention.notification_days``
* ``idempotency_keys`` older than ``retention.idempotency_key_hours``
* **unengaged contacts** - no outreach, no thread, created more than
  ``retention.unengaged_contact_days`` (default 365) ago - are GDPR **hard
  deleted** with a ``suppression_list`` entry so they are never re-discovered.

``suppression_list`` is **never** touched by this job. ``dry_run`` reports the
counts without writing.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.domains.ai.models import LlmCall
from app.domains.analytics.models import ActivityEntry
from app.domains.companies.models import CompanySource
from app.domains.contacts.models import Contact
from app.domains.notifications.models import Notification
from app.domains.outreach.models import OutreachMessage
from app.domains.suppression.models import SuppressionReason
from app.domains.suppression.service import SuppressionService
from app.domains.threads.models import Thread
from app.pipelines.base import RunTracker
from app.pipelines.models import PipelineRun

logger = get_logger(__name__)

RETENTION_KIND = "retention"

_DEFAULTS: dict[str, int] = {
    "retention.activity_log_days": 180,
    "retention.llm_calls_days": 120,
    "retention.raw_payload_days": 90,
    "retention.pipeline_run_days": 90,
    "retention.notification_days": 90,
    "retention.idempotency_key_hours": 48,
    "retention.unengaged_contact_days": 365,
}

_TERMINAL_NOTIFICATION = ("sent", "failed", "skipped")


#: hard floor per key so a fat-fingered ``0`` in settings can never purge everything
_FLOOR: dict[str, int] = {
    "retention.activity_log_days": 7,
    "retention.llm_calls_days": 7,
    "retention.raw_payload_days": 7,
    "retention.pipeline_run_days": 7,
    "retention.notification_days": 7,
    "retention.idempotency_key_hours": 1,
    "retention.unengaged_contact_days": 90,
}


def _cfg(session: Session, key: str) -> int:
    from app.domains.settings.service import SettingsService

    value = SettingsService(session).get_effective_map().get(key, _DEFAULTS[key])
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = _DEFAULTS[key]
    return max(parsed, _FLOOR[key])


def purge(
    session: Session, *, dry_run: bool = False, now: datetime | None = None
) -> dict[str, int]:
    now = now or datetime.now(UTC)
    counts: dict[str, int] = {}

    def _sweep(label: str, model: Any, cutoff: datetime, column: Any) -> None:
        n = int(session.scalar(select(func.count()).select_from(model).where(column < cutoff)) or 0)
        counts[label] = n
        if n and not dry_run:
            session.execute(delete(model).where(column < cutoff))

    _sweep(
        "activity_log",
        ActivityEntry,
        now - timedelta(days=_cfg(session, "retention.activity_log_days")),
        ActivityEntry.occurred_at,
    )
    _sweep(
        "llm_calls",
        LlmCall,
        now - timedelta(days=_cfg(session, "retention.llm_calls_days")),
        LlmCall.created_at,
    )
    _sweep(
        "pipeline_runs",
        PipelineRun,
        now - timedelta(days=_cfg(session, "retention.pipeline_run_days")),
        PipelineRun.started_at,
    )

    # raw payloads: keep the row, drop the blob
    raw_cutoff = now - timedelta(days=_cfg(session, "retention.raw_payload_days"))
    raw_n = int(
        session.scalar(
            select(func.count())
            .select_from(CompanySource)
            .where(CompanySource.last_seen_at < raw_cutoff, CompanySource.raw_payload.is_not(None))
        )
        or 0
    )
    counts["raw_payloads_cleared"] = raw_n
    if raw_n and not dry_run:
        session.execute(
            update(CompanySource)
            .where(CompanySource.last_seen_at < raw_cutoff, CompanySource.raw_payload.is_not(None))
            .values(raw_payload=None)
        )

    # notifications in a terminal state
    notif_cutoff = now - timedelta(days=_cfg(session, "retention.notification_days"))
    notif_n = int(
        session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.created_at < notif_cutoff,
                Notification.status.in_(_TERMINAL_NOTIFICATION),
            )
        )
        or 0
    )
    counts["notifications"] = notif_n
    if notif_n and not dry_run:
        session.execute(
            delete(Notification).where(
                Notification.created_at < notif_cutoff,
                Notification.status.in_(_TERMINAL_NOTIFICATION),
            )
        )

    # idempotency keys (hours)
    idem_cutoff = now - timedelta(hours=_cfg(session, "retention.idempotency_key_hours"))
    _purge_idempotency(session, idem_cutoff, counts, dry_run)

    counts["unengaged_contacts"] = _purge_unengaged_contacts(
        session,
        now - timedelta(days=_cfg(session, "retention.unengaged_contact_days")),
        dry_run=dry_run,
    )

    if not dry_run:
        session.flush()
    logger.info("retention_purge", dry_run=dry_run, counts=counts)
    return counts


def _purge_idempotency(
    session: Session, cutoff: datetime, counts: dict[str, int], dry_run: bool
) -> None:
    from app.domains.ops.models import IdempotencyKey

    n = int(
        session.scalar(
            select(func.count())
            .select_from(IdempotencyKey)
            .where(IdempotencyKey.created_at < cutoff)
        )
        or 0
    )
    counts["idempotency_keys"] = n
    if n and not dry_run:
        session.execute(delete(IdempotencyKey).where(IdempotencyKey.created_at < cutoff))


def _purge_unengaged_contacts(session: Session, cutoff: datetime, *, dry_run: bool) -> int:
    """Hard-delete contacts with zero engagement older than ``cutoff`` and suppress
    their email so re-discovery cannot re-add them (``docs/compliance.md``)."""
    engaged_company_contacts = select(OutreachMessage.contact_id).where(
        OutreachMessage.contact_id.is_not(None)
    )
    threaded_contacts = select(Thread.contact_id).where(Thread.contact_id.is_not(None))
    stmt = select(Contact).where(
        Contact.deleted_at.is_(None),
        Contact.created_at < cutoff,
        Contact.id.not_in(engaged_company_contacts),
        Contact.id.not_in(threaded_contacts),
    )
    victims = list(session.scalars(stmt))
    if not dry_run:
        suppression = SuppressionService(session)
        for contact in victims:
            if contact.email:
                suppression.suppress_email(contact.email, SuppressionReason.RETENTION)
            session.delete(contact)
        session.flush()
    return len(victims)


def run_retention(session: Session, run: PipelineRun, *, dry_run: bool = False) -> dict[str, Any]:
    tracker = RunTracker(session, run)
    with tracker.stage("retention:purge") as outcome:
        counts = purge(session, dry_run=dry_run)
        outcome.stats.update({k: v for k, v in counts.items() if isinstance(v, int)})
    stats: dict[str, Any] = {"dry_run": dry_run, **counts}
    tracker.finalize(stats)
    return stats


def run_retention_sync(
    session: Session, run: PipelineRun, *, dry_run: bool = False
) -> dict[str, Any]:
    return run_retention(session, run, dry_run=dry_run)
