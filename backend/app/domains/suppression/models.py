"""ORM model for `suppression_list` (DATABASE.md section 2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Text, func
from sqlalchemy.dialects.postgresql import CITEXT, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class SuppressionKind(StrEnum):
    EMAIL = "email"
    DOMAIN = "domain"


class SuppressionReason(StrEnum):
    BOUNCE = "bounce"
    COMPLAINT = "complaint"
    OPT_OUT = "opt_out"
    MANUAL = "manual"
    GDPR = "gdpr"
    #: hard-deleted by the M11 retention purge (unengaged > 12 months)
    RETENTION = "retention"


class SuppressionEntry(Base):
    __tablename__ = "suppression_list"
    __table_args__ = (
        CheckConstraint("kind IN ('email', 'domain')", name="kind"),
        CheckConstraint(
            "reason IN ('bounce', 'complaint', 'opt_out', 'manual', 'gdpr', 'retention')",
            name="reason",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    value: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
