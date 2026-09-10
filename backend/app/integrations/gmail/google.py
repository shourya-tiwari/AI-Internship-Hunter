"""Google adapter for :class:`GmailClient` - OAuth2 + Gmail REST over httpx."""

from __future__ import annotations

import base64
import binascii
from datetime import UTC, datetime
from email.utils import parseaddr
from typing import Any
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
    HistoryPage,
    InboundMessage,
    OAuthTokenSet,
    OutgoingEmail,
    SentEmail,
)

logger = get_logger(__name__)

_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105 - endpoint URL, not a secret
_API = "https://gmail.googleapis.com/gmail/v1/users/me"
_SEND_URI = f"{_API}/messages/send"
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

    # -- inbox reads (M8) --------------------------------------------------
    async def _get(self, access_token: str, path: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=self._settings.gmail_http_timeout) as client:
                resp = await client.get(
                    f"{_API}{path}",
                    headers={"Authorization": f"Bearer {access_token}"},
                    params=params,
                )
        except httpx.HTTPError as exc:
            raise GmailTransientError(f"gmail read unreachable: {exc}") from exc
        if resp.status_code in (401, 403):
            raise GmailAuthError(f"gmail read auth error {resp.status_code}: {resp.text[:200]}")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise GmailTransientError(f"gmail read {resp.status_code}: {resp.text[:200]}")
        if resp.status_code != 200:
            raise GmailPermanentError(f"gmail read {resp.status_code}: {resp.text[:200]}")
        data: dict[str, Any] = resp.json()
        return data

    async def get_profile(self, access_token: str) -> dict[str, str]:
        data = await self._get(access_token, "/profile", {})
        return {k: str(v) for k, v in data.items()}

    async def list_history(self, access_token: str, start_history_id: str) -> HistoryPage:
        message_ids: list[str] = []
        page_token: str | None = None
        new_history_id: str | None = start_history_id
        while True:
            params: dict[str, Any] = {
                "startHistoryId": start_history_id,
                "historyTypes": "messageAdded",
            }
            if page_token:
                params["pageToken"] = page_token
            data = await self._get(access_token, "/history", params)
            new_history_id = str(data.get("historyId") or new_history_id)
            for entry in data.get("history", []):
                for added in entry.get("messagesAdded", []):
                    mid = added.get("message", {}).get("id")
                    if mid:
                        message_ids.append(str(mid))
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return HistoryPage(
            message_ids=list(dict.fromkeys(message_ids)), new_history_id=new_history_id
        )

    async def list_message_ids(
        self, access_token: str, query: str, *, max_results: int = 50
    ) -> list[str]:
        data = await self._get(access_token, "/messages", {"q": query, "maxResults": max_results})
        return [str(m["id"]) for m in data.get("messages", [])]

    async def get_message(self, access_token: str, message_id: str) -> InboundMessage:
        data = await self._get(access_token, f"/messages/{message_id}", {"format": "full"})
        return _parse_message(data)


def _b64url_decode(raw: str) -> bytes:
    pad = "=" * (-len(raw) % 4)
    try:
        return base64.urlsafe_b64decode(raw + pad)
    except (binascii.Error, ValueError):
        return b""


def _extract_body(payload: dict[str, Any]) -> str:
    mime = payload.get("mimeType", "")
    body = payload.get("body", {})
    if mime == "text/plain" and body.get("data"):
        return _b64url_decode(body["data"]).decode("utf-8", "replace")
    for part in payload.get("parts", []):
        text = _extract_body(part)
        if text:
            return text
    # fall back to any html-stripped-ish content
    if mime == "text/html" and body.get("data"):
        html = _b64url_decode(body["data"]).decode("utf-8", "replace")
        return html
    return ""


def _parse_message(data: dict[str, Any]) -> InboundMessage:
    payload = data.get("payload", {})
    headers = {
        str(h.get("name", "")).lower(): str(h.get("value", "")) for h in payload.get("headers", [])
    }
    name, addr = parseaddr(headers.get("from", ""))
    internal = data.get("internalDate")
    received = (
        datetime.fromtimestamp(int(internal) / 1000, tz=UTC) if internal else datetime.now(UTC)
    )
    return InboundMessage(
        gmail_message_id=str(data["id"]),
        gmail_thread_id=str(data.get("threadId", "")),
        from_email=addr.lower(),
        from_name=name,
        subject=headers.get("subject", ""),
        snippet=str(data.get("snippet", "")),
        body_text=_extract_body(payload)[:20000],
        received_at=received,
        headers=headers,
        label_ids=[str(x) for x in data.get("labelIds", [])],
    )
