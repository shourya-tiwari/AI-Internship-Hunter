"""Analytics endpoints (API_SPEC.md section 4.9).

M3 ships ``/analytics/ai-spend``; M8 adds ``/analytics/outreach`` (the delivery /
reply funnel); the weekly rollup + dashboard land in M10.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.responses import Envelope
from app.core.security import Principal, require_owner
from app.domains.ai.service import AiLedgerService
from app.domains.threads.analytics import OutreachAnalyticsService

router = APIRouter(prefix="/analytics", tags=["analytics"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]


@router.get("/ai-spend", response_model=Envelope[dict[str, Any]])
def ai_spend(_: OwnerDep, session: DbDep) -> Envelope[dict[str, Any]]:
    return Envelope(data=AiLedgerService(session).spend_report())


@router.get("/outreach", response_model=Envelope[dict[str, Any]])
def outreach_analytics(
    _: OwnerDep, session: DbDep, days: int = Query(30, ge=1, le=365)
) -> Envelope[dict[str, Any]]:
    return Envelope(data=OutreachAnalyticsService(session).report(days=days))
