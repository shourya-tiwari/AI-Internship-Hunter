"""ORM model for `jobs` (DATABASE.md section 2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:
    from app.domains.companies.models import Company

JOB_STATUSES: tuple[str, ...] = ("open", "closed", "unknown")

EMPLOYMENT_TYPES: tuple[str, ...] = (
    "full-time",
    "part-time",
    "internship",
    "contract",
    "temporary",
    "other",
)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(f"status IN ({', '.join(repr(v) for v in JOB_STATUSES)})", name="status"),
        CheckConstraint(
            "employment_type IS NULL OR employment_type IN ("
            f"{', '.join(repr(v) for v in EMPLOYMENT_TYPES)})",
            name="employment_type",
        ),
        Index(
            "uq_jobs_ats_provider_ats_job_id",
            "ats_provider",
            "ats_job_id",
            unique=True,
            postgresql_where=text("ats_job_id IS NOT NULL"),
        ),
        Index("ix_jobs_company_id_is_internship_status", "company_id", "is_internship", "status"),
        Index("ix_jobs_status_posted_at", "status", text("posted_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    ats_provider: Mapped[str | None] = mapped_column(Text)
    ats_job_id: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    is_remote: Mapped[bool | None] = mapped_column()
    employment_type: Mapped[str | None] = mapped_column(Text)
    is_internship: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    is_early_career: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    description: Mapped[str | None] = mapped_column(Text)
    description_hash: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'open'"))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    company: Mapped[Company] = relationship(back_populates="jobs")
