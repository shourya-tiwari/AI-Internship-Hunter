"""Celery tasks."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.core.db import session_scope
from app.core.logging import bind_correlation_id, get_logger
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(name="workers.heartbeat")  # type: ignore[untyped-decorator]
def heartbeat() -> dict[str, Any]:
    """No-op periodic task: proves Beat -> broker -> worker -> DB all work (M0)."""
    bind_correlation_id(None)
    with session_scope() as session:
        db_ok = session.execute(text("SELECT 1")).scalar() == 1
    logger.info("heartbeat", db_ok=db_ok)
    return {"ok": True, "db_ok": db_ok}
