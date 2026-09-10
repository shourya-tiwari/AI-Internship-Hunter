"""Google adapter for :class:`GmailClient` - OAuth2 + Gmail REST over httpx."""

from __future__ import annotations

from urllib.parse import urlencode

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.integrations.gmail.base import (
    GMAIL_SCOPES,
    GmailAuthError,
    GmailClient,
    GmailPermanentError,
    GmailTransientError,
    OAuthTokenSet,
    OutgoingEmail,
    SentEmail,
)

logger = get_logger(__name__)

_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105 - endpoint URL, not a secret
_SEND_URI = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
_USERINFO_URI = "https://openidconnect.googleapis.com/v1/userinfo"


class GoogleGmailClient(GmailClient):
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _require_client(self) -> tuple[str, str]:
        s = self._settings
        if not s.google_client_id or not s.google_client_secret:
            raise GmailAuthError("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are not configured")
        return s.google_client_id, s.google_client_secret

    def authorization_url(self, state: str) -> str:
        client_id, _ = self._require_client()
        params = {
            "client_id": client_id,
            "redirect_uri": self._settings.google_oauth_redirect_uri,
            "response_type": "code",
            "scope": " ".join(GMAIL_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
        return f"{_AUTH_URI}?{urlencode(params)}"

    async def _token_request(self, form: dict[str, str]) -> dict[str, object]:
        client_id, client_secret = self._require_client()
        form = {**form, "client_id": client_id, "client_secret": client_secret}
        try:
            async with httpx.AsyncClient(timeout=self._settings.gmail_http_timeout) as client:
                resp = await client.post(_TOKEN_URI, data=form)
        except httpx.HTTPError as exc:
            raise GmailTransientError(f"token endpoint unreachable: {exc}") from exc
        if resp.status_code >= 500 or resp.status_code == 429:
            raise GmailTransientError(f"token endpoint {resp.status_code}: {resp.text[:200]}")
        if resp.status_code != 200:
            raise GmailAuthError(f"token endpoint {resp.status_code}: {resp.text[:300]}")
        data: dict[str, object] = resp.json()
        return data

    async def _userinfo_email(self, access_token: str) -> str | None:
        try:
            async with httpx.AsyncClient(timeout=self._settings.gmail_http_timeout) as client:
                resp = await client.get(
                    _USERINFO_URI, headers={"Authorization": f"Bearer {access_token}"}
                )
            if resp.status_code == 200:
                email = resp.json().get("email")
                return str(email) if email else None
        except httpx.HTTPError as exc:
            logger.info("gmail_userinfo_failed", error=str(exc))
        return None

    async def exchange_code(self, code: str) -> OAuthTokenSet:
        data = await self._token_request(
            {
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": self._settings.google_oauth_redirect_uri,
            }
        )
        tokens = OAuthTokenSet.from_response(data)
        if not tokens.refresh_token:
            raise GmailAuthError(
                "Google did not return a refresh token - revoke the app's access and reconnect"
            )
        if not tokens.email_address:
            tokens.email_address = await self._userinfo_email(tokens.access_token)
        return tokens

    async def refresh(self, refresh_token: str) -> OAuthTokenSet:
        data = await self._token_request(
            {"refresh_token": refresh_token, "grant_type": "refresh_token"}
        )
        return OAuthTokenSet.from_response(data, refresh_fallback=refresh_token)

    async def send(self, access_token: str, email: OutgoingEmail) -> SentEmail:
        payload: dict[str, object] = {"raw": email.to_mime_base64()}
        if email.thread_id:
            payload["threadId"] = email.thread_id
        try:
            async with httpx.AsyncClient(timeout=self._settings.gmail_http_timeout) as client:
                resp = await client.post(
                    _SEND_URI,
                    headers={"Authorization": f"Bearer {access_token}"},
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise GmailTransientError(f"gmail send unreachable: {exc}") from exc

        if resp.status_code == 200:
            body = resp.json()
            return SentEmail(
                gmail_message_id=str(body["id"]), gmail_thread_id=str(body.get("threadId", ""))
            )
        if resp.status_code in (401, 403):
            raise GmailAuthError(f"gmail send auth error {resp.status_code}: {resp.text[:300]}")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise GmailTransientError(f"gmail send {resp.status_code}: {resp.text[:300]}")
        raise GmailPermanentError(f"gmail send rejected {resp.status_code}: {resp.text[:300]}")
