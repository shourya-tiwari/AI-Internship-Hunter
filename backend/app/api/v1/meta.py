"""``GET /me`` - identity of the authenticated owner (API_SPEC.md section 2)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.responses import Envelope
from app.core.security import Principal, require_owner
from app.domains.profile.service import ProfileService

router = APIRouter(tags=["meta"])


class Me(BaseModel):
    email: str | None
    role: Literal["owner"] = "owner"
    profile_complete: bool


@router.get("/me", response_model=Envelope[Me])
def me(
    principal: Principal = Depends(require_owner),
    session: Session = Depends(get_db),
) -> Envelope[Me]:
    return Envelope(
        data=Me(
            email=principal.email,
            profile_complete=ProfileService(session).is_complete(),
        )
    )
