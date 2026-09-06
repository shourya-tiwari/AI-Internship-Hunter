"""Gmail integration state.

Secrets in ``oauth_tokens`` are encrypted at the application layer before they are
written (M6); M0 only creates the table. Both tables are effectively singletons for
this single-user system (ADR-001).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class OAuthToken(Base):
    __tablename__ = "oauth_tokens"

    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    # Ciphertext (Fernet) - never store plaintext tokens. Populated from M6.
    access_token: Mapped[str | None] = mapped_column(Text)
    refresh_token: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class GmailSyncState(Base):
    __tablename__ = "gmail_sync_state"
    __table_args__ = (CheckConstraint("id IS TRUE", name="singleton"),)

    id: Mapped[bool] = mapped_column(Boolean, primary_key=True, default=True)
    history_id: Mapped[str | None] = mapped_column(String(64))
    watch_expiration: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_full_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
