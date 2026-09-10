"""Gmail OAuth connect flow (API_SPEC.md section 4.10, M6).

The Google redirect URI points at a **frontend** page; that page POSTs the
authorization ``code`` back to ``/gmail/connect`` under the owner's session, so the
token exchange itself is always authenticated.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.responses import Envelope
from app.core.security import Principal, require_owner, require_owner_or_service
from app.domains.email.oauth_service import OAuthTokenService
from app.domains.email.schemas import GmailAuthUrlRead, GmailConnectionRead

router = APIRouter(prefix="/gmail", tags=["gmail"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]
OwnerOrServiceDep = Annotated[Principal, Depends(require_owner_or_service)]


class ConnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    state: str | None = None


@router.get("/status", response_model=Envelope[GmailConnectionRead])
def gmail_status(_: OwnerOrServiceDep, session: DbDep) -> Envelope[GmailConnectionRead]:
    conn = OAuthTokenService(session).connection()
    return Envelope(data=GmailConnectionRead(**asdict(conn)))


@router.get("/oauth-url", response_model=Envelope[GmailAuthUrlRead])
def gmail_oauth_url(_: OwnerDep, session: DbDep) -> Envelope[GmailAuthUrlRead]:
    url, state = OAuthTokenService(session).authorization_url()
    return Envelope(data=GmailAuthUrlRead(authorization_url=url, state=state))


@router.post("/connect", response_model=Envelope[GmailConnectionRead])
async def gmail_connect(
    payload: ConnectRequest, _: OwnerDep, session: DbDep
) -> Envelope[GmailConnectionRead]:
    conn = await OAuthTokenService(session).handle_callback(payload.code)
    return Envelope(data=GmailConnectionRead(**asdict(conn)))


@router.post("/disconnect", response_model=Envelope[GmailConnectionRead])
def gmail_disconnect(_: OwnerDep, session: DbDep) -> Envelope[GmailConnectionRead]:
    OAuthTokenService(session).disconnect()
    return Envelope(data=GmailConnectionRead(connected=False))
