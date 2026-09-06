"""HTTP routes for runtime settings (owner only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.responses import Envelope
from app.core.security import Principal, require_owner
from app.domains.settings.schemas import SettingsPatch, SettingsResponse
from app.domains.settings.service import SettingsService

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=Envelope[SettingsResponse])
def get_settings_route(
    _: Principal = Depends(require_owner),
    session: Session = Depends(get_db),
) -> Envelope[SettingsResponse]:
    return Envelope(data=SettingsService(session).get_grouped())


@router.patch("", response_model=Envelope[SettingsResponse])
def patch_settings_route(
    payload: SettingsPatch,
    _: Principal = Depends(require_owner),
    session: Session = Depends(get_db),
) -> Envelope[SettingsResponse]:
    return Envelope(data=SettingsService(session).apply(payload.updates))
