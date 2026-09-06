"""ORM model for the singleton ``profile`` table."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Profile(Base):
    """The operator's profile. Exactly one row, ``id`` is always ``True``."""

    __tablename__ = "profile"
    __table_args__ = (CheckConstraint("id IS TRUE", name="singleton"),)

    id: Mapped[bool] = mapped_column(Boolean, primary_key=True, default=True)

    full_name: Mapped[str | None] = mapped_column(String(200))
    headline: Mapped[str | None] = mapped_column(String(300))
    summary: Mapped[str | None] = mapped_column(Text)

    portfolio_url: Mapped[str | None] = mapped_column(String(500))
    github_url: Mapped[str | None] = mapped_column(String(500))
    linkedin_url: Mapped[str | None] = mapped_column(String(500))

    skills: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    projects: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    target_roles: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    target_locations: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    exclusions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    from_email: Mapped[str | None] = mapped_column(String(320))
    sending_timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Asia/Kolkata"
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
