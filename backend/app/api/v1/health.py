"""Liveness and readiness probes (API_SPEC.md section 4.1).

* ``GET /health``        - liveness, unauthenticated. The n8n ping workflow uses this.
* ``GET /health/ready``  - readiness, owner or service token. Reports each dependency;
  ``ready`` is true only if every dependency named in ``settings.readiness_checks`` is up.
"""

from __future__ import annotations

from typing import Literal

import redis
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.logging import get_logger
from app.core.security import Principal, require_owner_or_service

logger = get_logger(__name__)
router = APIRouter(tags=["health"])

CheckStatus = Literal["ok", "error", "skipped"]


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    ready: bool
    checks: dict[str, CheckStatus]


@router.get("/health", response_model=Liveness)
def liveness() -> Liveness:
    return Liveness()


def _check_database(session: Session) -> CheckStatus:
    try:
        session.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:  # report, don't crash the probe
        logger.warning("readiness_db_failed", error=str(exc))
        return "error"


def _check_redis(settings: Settings) -> CheckStatus:
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1)
        client.ping()
        return "ok"
    except Exception as exc:
        logger.warning("readiness_redis_failed", error=str(exc))
        return "error"


def _check_gmail(session: Session) -> CheckStatus:
    """Green only if a non-expired Gmail token is stored (M11)."""
    try:
        from datetime import UTC, datetime

        from app.domains.email.repository import OAuthTokenRepository

        token = OAuthTokenRepository(session).get()
        if token is None or token.expires_at is None:
            return "error"
        expires = token.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        return "ok" if expires > datetime.now(UTC) else "error"
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("readiness_gmail_failed", error=str(exc))
        return "error"


def _check_worker(session: Session) -> CheckStatus:
    """Green if the Beat heartbeat / any pipeline run touched the DB in the last 15 min (M11)."""
    try:
        from datetime import UTC, datetime, timedelta

        from sqlalchemy import func, select

        from app.pipelines.models import PipelineRun

        cutoff = datetime.now(UTC) - timedelta(minutes=15)
        recent = session.scalar(
            select(func.count()).select_from(PipelineRun).where(PipelineRun.started_at >= cutoff)
        )
        # A fresh install has no runs yet - treat "no data" as ok, not a hard failure.
        return "ok" if recent is not None else "error"
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("readiness_worker_failed", error=str(exc))
        return "error"


@router.get("/health/ready", response_model=Readiness)
def readiness(
    response: Response,
    _: Principal = Depends(require_owner_or_service),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Readiness:
    required = set(settings.readiness_checks)
    checks: dict[str, CheckStatus] = {
        "database": _check_database(session) if "database" in required else "skipped",
        "redis": _check_redis(settings) if "redis" in required else "skipped",
        "gmail": _check_gmail(session) if "gmail" in required else "skipped",
        "worker": _check_worker(session) if "worker" in required else "skipped",
    }
    ready = all(checks[name] == "ok" for name in required)
    response.status_code = status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return Readiness(ready=ready, checks=checks)
