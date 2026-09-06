"""HTTP routes for the candidate profile (owner only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.responses import Envelope
from app.core.security import Principal, require_owner
from app.domains.profile.schemas import ProfileResponse, ProfileUpdate
from app.domains.profile.service import ProfileService

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("", response_model=Envelope[ProfileResponse])
def get_profile_route(
    _: Principal = Depends(require_owner),
    session: Session = Depends(get_db),
) -> Envelope[ProfileResponse]:
    return Envelope(data=ProfileService(session).get())


@router.put("", response_model=Envelope[ProfileResponse])
def put_profile_route(
    payload: ProfileUpdate,
    _: Principal = Depends(require_owner),
    session: Session = Depends(get_db),
) -> Envelope[ProfileResponse]:
    return Envelope(data=ProfileService(session).replace(payload))
