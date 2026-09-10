"""Integration tests for the Gmail OAuth connect flow (M6)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.core.crypto import decrypt, encrypt
from app.domains.email.models import OAuthToken
from app.domains.email.oauth_service import OAuthTokenService
from app.domains.email.repository import OAuthTokenRepository
from tests.fakes.gmail import FakeGmailClient


async def test_connect_stores_encrypted_tokens(db_session: Session) -> None:
    gmail = FakeGmailClient(email_address="hire@sending.example")
    svc = OAuthTokenService(db_session, client=gmail)

    conn = await svc.handle_callback("auth-code-123")
    assert conn.connected and conn.email_address == "hire@sending.example"

    row = db_session.get(OAuthToken, "google")
    assert row is not None and row.access_token and row.refresh_token
    assert row.access_token != "access-auth-code-123"  # ciphertext at rest
    assert decrypt(row.access_token) == "access-auth-code-123"
    assert decrypt(row.refresh_token) == "refresh-token"


async def test_get_valid_access_token_refreshes_when_expiring(db_session: Session) -> None:
    OAuthTokenRepository(db_session).upsert(
        access_token=encrypt("stale"),
        refresh_token=encrypt("refresh-token"),
        scope="s",
        email_address="hire@sending.example",
        expires_at=datetime.now(UTC) - timedelta(minutes=1),  # already expired
    )
    gmail = FakeGmailClient()
    token, email = await OAuthTokenService(db_session, client=gmail).get_valid_access_token()
    assert token == "access-refreshed-1" and email == "hire@sending.example"
    assert gmail.refresh_calls == 1


async def test_get_valid_access_token_uses_cached_when_fresh(db_session: Session) -> None:
    OAuthTokenRepository(db_session).upsert(
        access_token=encrypt("fresh-token"),
        refresh_token=encrypt("refresh-token"),
        scope="s",
        email_address="hire@sending.example",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    gmail = FakeGmailClient()
    token, _ = await OAuthTokenService(db_session, client=gmail).get_valid_access_token()
    assert token == "fresh-token" and gmail.refresh_calls == 0


def test_disconnect_removes_the_row(db_session: Session) -> None:
    OAuthTokenRepository(db_session).upsert(
        access_token=encrypt("x"),
        refresh_token=encrypt("y"),
        scope="s",
        email_address="hire@sending.example",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    svc = OAuthTokenService(db_session, client=FakeGmailClient())
    assert svc.connection().connected
    svc.disconnect()
    assert not svc.connection().connected


async def test_wrong_sending_domain_is_rejected(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("GMAIL_SENDING_DOMAIN", "sending.example")
    gmail = FakeGmailClient(email_address="me@gmail.com")
    from app.core.errors import ConflictError

    with pytest.raises(ConflictError):
        await OAuthTokenService(db_session, client=gmail).handle_callback("code")
    get_settings.cache_clear()


def test_connect_via_api(
    client, owner_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.domains.email import oauth_service as oauth_module

    monkeypatch.setattr(oauth_module, "build_gmail_client", lambda: FakeGmailClient())
    resp = client.post("/api/v1/gmail/connect", json={"code": "abc"}, headers=owner_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["connected"] is True

    status = client.get("/api/v1/gmail/status", headers=owner_headers)
    assert status.status_code == 200 and status.json()["data"]["connected"] is True

    assert client.get("/api/v1/gmail/oauth-url", headers=owner_headers).status_code == 200
    assert client.post("/api/v1/gmail/disconnect", headers=owner_headers).status_code == 200
