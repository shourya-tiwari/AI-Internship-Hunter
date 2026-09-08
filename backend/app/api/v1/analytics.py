"""Analytics endpoints (API_SPEC.md section 4.9).

M3 ships ``/analytics/ai-spend``; the funnel / weekly rollups arrive in M10.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.responses import Envelope
from app.core.security import Principal, require_owner
from app.domains.ai.service import AiLedgerService

router = APIRouter(prefix="/analytics", tags=["analytics"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]


@router.get("/ai-spend", response_model=Envelope[dict[str, Any]])
def ai_spend(_: OwnerDep, session: DbDep) -> Envelope[dict[str, Any]]:
    return Envelope(data=AiLedgerService(session).spend_report())
