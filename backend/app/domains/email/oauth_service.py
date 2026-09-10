"""Gmail OAuth token lifecycle (M6, ADR-028).

Stores the encrypted token set, mints the consent URL, handles the callback, and
hands the dispatcher a *valid* (refreshed if near expiry) access token. All
ciphertext handling goes through ``core/crypto``.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt, encrypt, is_configured
from app.core.errors import ConflictError, DependencyUnavailableError
from app.core.logging import get_logger
from app.domains.email.repository import OAuthTokenRepository
from app.integrations.gmail.base import GmailAuthError, GmailClient, build_gmail_client

logger = get_logger(__name__)

_REFRESH_SKEW = timedelta(minutes=10)


@dataclass(slots=True)
class GmailConnection:
    connected: bool
    email_address: str | None = None
    scope: str | None = None
    expires_at: datetime | None = None
    sending_domain_ok: bool = True


class OAuthTokenService:
    def __init__(self, session: Session, *, client: GmailClient | None = None) -> None:
        self._session = session
        self._repo = OAuthTokenRepository(session)
        self._client = client or build_gmail_client()

    # -- connect flow -------------------------------------------------------
    def authorization_url(self) -> tuple[str, str]:
        if not is_configured():
            raise DependencyUnavailableError(
                "TOKEN_ENCRYPTION_KEY is not configured - cannot store Gmail tokens"
            )
        state = secrets.token_urlsafe(24)
        return self._client.authorization_url(state), state

    async def handle_callback(self, code: str) -> GmailConnection:
        tokens = await self._client.exchange_code(code)
        self._check_sending_domain(tokens.email_address)
        self._repo.upsert(
            access_token=encrypt(tokens.access_token),
            refresh_token=encrypt(tokens.refresh_token) if tokens.refresh_token else None,
            scope=tokens.scope,
            email_address=tokens.email_address,
            expires_at=tokens.expires_at,
        )
        logger.info("gmail_connected", email=tokens.email_address)
        return self.connection()

    def disconnect(self) -> None:
        self._repo.delete()
        logger.info("gmail_disconnected")

    # -- status -----------------------------------------------------------------
    def connection(self) -> GmailConnection:
        row = self._repo.get()
        if row is None or not row.access_token:
            return GmailConnection(connected=False)
        return GmailConnection(
            connected=True,
            email_address=row.email_address,
            scope=row.scope,
            expires_at=row.expires_at,
            sending_domain_ok=self._domain_ok(row.email_address),
        )

    # -- dispatcher entrypoint --------------------------------------------------
    async def get_valid_access_token(self) -> tuple[str, str | None]:
        """Return ``(access_token, sender_email)``, refreshing if it expires soon."""
        row = self._repo.get()
        if row is None or not row.access_token:
            raise DependencyUnavailableError("Gmail is not connected")
        expires_at = row.expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at is None or expires_at - _REFRESH_SKEW <= datetime.now(UTC):
            refresh_cipher = row.refresh_token
            if not refresh_cipher:
                raise DependencyUnavailableError("Gmail token expired and no refresh token stored")
            try:
                fresh = await self._client.refresh(decrypt(refresh_cipher))
            except GmailAuthError as exc:
                raise DependencyUnavailableError(f"Gmail token refresh failed: {exc}") from exc
            row = self._repo.upsert(
                access_token=encrypt(fresh.access_token),
                refresh_token=encrypt(fresh.refresh_token) if fresh.refresh_token else None,
                scope=fresh.scope or row.scope or "",
                email_address=fresh.email_address or row.email_address,
                expires_at=fresh.expires_at,
            )
            logger.info("gmail_token_refreshed", email=row.email_address)
        access_cipher = row.access_token
        if not access_cipher:
            raise DependencyUnavailableError("Gmail is not connected")
        return decrypt(access_cipher), row.email_address

    # -- helpers --------------------------------------------------------------
    def _domain_ok(self, email: str | None) -> bool:
        domain = get_settings().gmail_sending_domain.strip().lower()
        if not domain or not email:
            return True
        return email.strip().lower().endswith(f"@{domain}")

    def _check_sending_domain(self, email: str | None) -> None:
        if not self._domain_ok(email):
            raise ConflictError(
                f"connected account {email} is not on the configured sending domain "
                f"'{get_settings().gmail_sending_domain}'"
            )
