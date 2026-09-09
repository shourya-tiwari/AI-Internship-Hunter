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
            from app.pipelines.base import RunTracker

            RunTracker(session, run).fail(f"{type(exc).__name__}: {exc}")
            session.commit()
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
            from app.pipelines.base import RunTracker

            RunTracker(session, run).fail(f"{type(exc).__name__}: {exc}")
            session.commit()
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
            from app.pipelines.base import RunTracker

            RunTracker(session, run).fail(f"{type(exc).__name__}: {exc}")
            session.commit()
            raise
    logger.info("outreach_gen_done", run_id=run_id)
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
            from app.pipelines.base import RunTracker

            RunTracker(session, run).fail(f"{type(exc).__name__}: {exc}")
            session.commit()
            raise
    logger.info("research_done", run_id=run_id)
    return {"ok": True, "stats": stats}
