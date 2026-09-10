"""Celery tasks."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.core.logging import bind_correlation_id, get_logger
from app.workers.celery_app import celery_app

logger = get_logger(__name__)

#: Overridable in tests so the eager task can join the test transaction.
session_factory: Callable[[], AbstractContextManager[Session]] = session_scope


def _fail_run(session: Session, run: Any, exc: BaseException) -> None:
    """Record a stage failure on the run, emit ``pipeline_failed``, commit."""
    from app.core.events import PIPELINE_FAILED, DomainEvent, publish
    from app.pipelines.base import RunTracker

    error = f"{type(exc).__name__}: {exc}"
    RunTracker(session, run).fail(error)
    publish(
        DomainEvent(
            name=PIPELINE_FAILED,
            title=f"Pipeline stage failed: {run.kind}",
            summary=error[:500],
            entity_type="pipeline_run",
            entity_id=str(run.id),
            payload={"kind": run.kind, "error": error, "dedup": f"pipeline_failed:{run.id}"},
        ),
        session,
    )
    session.commit()


@celery_app.task(name="workers.drain_email_queue")  # type: ignore[untyped-decorator]
def drain_email_queue() -> dict[str, Any]:
    """Beat-owned send loop (ADR-007). Sends due `scheduled` rows via Gmail."""
    import asyncio

    from app.domains.email.dispatcher import run_dispatch

    bind_correlation_id(None)
    with session_factory() as session:
        stats = asyncio.run(run_dispatch(session))
    logger.info("email_dispatch_done", stats=stats)
    return {"ok": True, "stats": stats}


@celery_app.task(name="workers.refresh_gmail_token")  # type: ignore[untyped-decorator]
def refresh_gmail_token() -> dict[str, Any]:
    """Refresh the Gmail access token ahead of expiry so a send never stalls on auth."""
    import asyncio

    from app.core.errors import DependencyUnavailableError
    from app.domains.email.oauth_service import OAuthTokenService

    bind_correlation_id(None)
    with session_factory() as session:
        try:
            asyncio.run(OAuthTokenService(session).get_valid_access_token())
        except DependencyUnavailableError as exc:
            logger.info("gmail_token_refresh_skipped", reason=str(exc))
            return {"ok": False, "reason": str(exc)}
    return {"ok": True}


@celery_app.task(name="workers.heartbeat")  # type: ignore[untyped-decorator]
def heartbeat() -> dict[str, Any]:
    """No-op periodic task: proves Beat -> broker -> worker -> DB all work (M0)."""
    bind_correlation_id(None)
    with session_scope() as session:
        db_ok = session.execute(text("SELECT 1")).scalar() == 1
    logger.info("heartbeat", db_ok=db_ok)
    return {"ok": True, "db_ok": db_ok}


@celery_app.task(name="workers.run_discovery")  # type: ignore[untyped-decorator]
def run_discovery_task(
    run_id: str, provider_keys: list[str] | None = None, correlation_id: str | None = None
) -> dict[str, Any]:
    """Run the discovery stage for an already-created ``pipeline_runs`` row."""
    from app.pipelines.discovery import run_discovery_sync
    from app.pipelines.models import PipelineRun

    bind_correlation_id(correlation_id)
    with session_factory() as session:
        run = session.get(PipelineRun, uuid.UUID(run_id))
        if run is None:
            logger.warning("discovery_run_missing", run_id=run_id)
            return {"ok": False, "reason": "run not found"}
        try:
            stats = run_discovery_sync(session, run, provider_keys=provider_keys)
        except Exception as exc:  # record failure on the run, then re-raise for visibility
            _fail_run(session, run, exc)
            raise
    logger.info("discovery_done", run_id=run_id)
    return {"ok": True, "stats": stats}


@celery_app.task(name="workers.run_contact_discovery")  # type: ignore[untyped-decorator]
def run_contact_discovery_task(
    run_id: str,
    company_ids: list[str] | None = None,
    force: bool = False,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Run the contact-discovery stage for an already-created ``pipeline_runs`` row."""
    from app.pipelines.contact_discovery import run_contact_discovery_sync
    from app.pipelines.models import PipelineRun

    bind_correlation_id(correlation_id)
    with session_factory() as session:
        run = session.get(PipelineRun, uuid.UUID(run_id))
        if run is None:
            logger.warning("contact_discovery_run_missing", run_id=run_id)
            return {"ok": False, "reason": "run not found"}
        try:
            stats = run_contact_discovery_sync(session, run, company_ids=company_ids, force=force)
        except Exception as exc:
            _fail_run(session, run, exc)
            raise
    logger.info("contact_discovery_done", run_id=run_id)
    return {"ok": True, "stats": stats}


@celery_app.task(name="workers.run_outreach_gen")  # type: ignore[untyped-decorator]
def run_outreach_gen_task(
    run_id: str,
    company_ids: list[str] | None = None,
    force: bool = False,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Run the outreach-generation stage for an already-created ``pipeline_runs`` row."""
    from app.pipelines.models import PipelineRun
    from app.pipelines.outreach_gen import run_outreach_gen_sync

    bind_correlation_id(correlation_id)
    with session_factory() as session:
        run = session.get(PipelineRun, uuid.UUID(run_id))
        if run is None:
            logger.warning("outreach_gen_run_missing", run_id=run_id)
            return {"ok": False, "reason": "run not found"}
        try:
            stats = run_outreach_gen_sync(session, run, company_ids=company_ids, force=force)
        except Exception as exc:
            _fail_run(session, run, exc)
            raise
    logger.info("outreach_gen_done", run_id=run_id)
    return {"ok": True, "stats": stats}


@celery_app.task(name="workers.run_reply_scan")  # type: ignore[untyped-decorator]
def run_reply_scan_task(run_id: str, correlation_id: str | None = None) -> dict[str, Any]:
    """Poll Gmail for inbound replies (M8)."""
    from app.pipelines.models import PipelineRun
    from app.pipelines.reply_scan import run_reply_scan_sync

    bind_correlation_id(correlation_id)
    with session_factory() as session:
        run = session.get(PipelineRun, uuid.UUID(run_id))
        if run is None:
            logger.warning("reply_scan_run_missing", run_id=run_id)
            return {"ok": False, "reason": "run not found"}
        try:
            stats = run_reply_scan_sync(session, run)
        except Exception as exc:
            _fail_run(session, run, exc)
            raise
    logger.info("reply_scan_done", run_id=run_id)
    return {"ok": True, "stats": stats}


@celery_app.task(name="workers.run_followups")  # type: ignore[untyped-decorator]
def run_followups_task(run_id: str, correlation_id: str | None = None) -> dict[str, Any]:
    """Draft replies, schedule due follow-ups, close exhausted threads (M8)."""
    from app.pipelines.followups import run_followups_sync
    from app.pipelines.models import PipelineRun

    bind_correlation_id(correlation_id)
    with session_factory() as session:
        run = session.get(PipelineRun, uuid.UUID(run_id))
        if run is None:
            logger.warning("followups_run_missing", run_id=run_id)
            return {"ok": False, "reason": "run not found"}
        try:
            stats = run_followups_sync(session, run)
        except Exception as exc:
            _fail_run(session, run, exc)
            raise
    logger.info("followups_done", run_id=run_id)
    return {"ok": True, "stats": stats}


@celery_app.task(name="workers.run_research")  # type: ignore[untyped-decorator]
def run_research_task(
    run_id: str,
    company_ids: list[str] | None = None,
    force: bool = False,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Run the research stage for an already-created ``pipeline_runs`` row."""
    from app.pipelines.models import PipelineRun
    from app.pipelines.research import run_research_sync

    bind_correlation_id(correlation_id)
    with session_factory() as session:
        run = session.get(PipelineRun, uuid.UUID(run_id))
        if run is None:
            logger.warning("research_run_missing", run_id=run_id)
            return {"ok": False, "reason": "run not found"}
        try:
            stats = run_research_sync(session, run, company_ids=company_ids, force=force)
        except Exception as exc:
            _fail_run(session, run, exc)
            raise
    logger.info("research_done", run_id=run_id)
    return {"ok": True, "stats": stats}


@celery_app.task(name="workers.deliver_notifications")  # type: ignore[untyped-decorator]
def deliver_notifications() -> dict[str, Any]:
    """Beat loop: send `pending` / `retrying` notifications over their channel (M9)."""
    import asyncio

    from app.domains.notifications.service import NotificationService

    bind_correlation_id(None)
    with session_factory() as session:
        stats = asyncio.run(NotificationService(session).deliver_due())
    logger.info("notifications_delivered", stats=stats)
    return {"ok": True, "stats": stats}


@celery_app.task(name="workers.run_reporting")  # type: ignore[untyped-decorator]
def run_reporting_task(
    run_id: str, kinds: list[str] | None = None, correlation_id: str | None = None
) -> dict[str, Any]:
    """Generate the daily/weekly/monthly summary report(s) (M10)."""
    from app.pipelines.models import PipelineRun
    from app.pipelines.reporting import run_reporting_sync

    bind_correlation_id(correlation_id)
    with session_factory() as session:
        run = session.get(PipelineRun, uuid.UUID(run_id))
        if run is None:
            logger.warning("reporting_run_missing", run_id=run_id)
            return {"ok": False, "reason": "run not found"}
        try:
            stats = run_reporting_sync(session, run, kinds=kinds)
        except Exception as exc:
            _fail_run(session, run, exc)
            raise
    logger.info("reporting_done", run_id=run_id)
    return {"ok": True, "stats": stats}
