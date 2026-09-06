"""ORM models for `companies` and `company_sources` (DATABASE.md section 2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.domains.companies.enums import (
    FUNDING_STAGES,
    HIRING_STATUSES,
    SIZE_BUCKETS,
    CompanyPriority,
    CompanyStatus,
)

if TYPE_CHECKING:
    from app.domains.contacts.models import Contact
    from app.domains.jobs.models import Job


def _pg_enum(enum_cls: type, name: str) -> Enum:
    return Enum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e])


def _in_list(column: str, values: tuple[str, ...], *, nullable: bool) -> str:
    allowed = ", ".join(repr(v) for v in values)
    check = f"{column} IN ({allowed})"
    return f"{column} IS NULL OR {check}" if nullable else check


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(_in_list("size_bucket", SIZE_BUCKETS, nullable=True), name="size_bucket"),
        CheckConstraint(
            _in_list("funding_stage", FUNDING_STAGES, nullable=False), name="funding_stage"
        ),
        CheckConstraint(
            _in_list("hiring_status", HIRING_STATUSES, nullable=False), name="hiring_status"
        ),
        Index(
            "uq_companies_domain",
            "domain",
            unique=True,
            postgresql_where=text("domain IS NOT NULL AND deleted_at IS NULL"),
        ),
        Index("ix_companies_status_priority", "status", "priority"),
        Index(
            "ix_companies_cooldown_until",
            "cooldown_until",
            postgresql_where=text("cooldown_until IS NOT NULL"),
        ),
        Index(
            "ix_companies_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
        Index("ix_companies_ai_domains", "ai_domains", postgresql_using="gin"),
        Index("ix_companies_deleted_at", "deleted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True)
    domain: Mapped[str | None] = mapped_column(CITEXT)
    website: Mapped[str | None] = mapped_column(Text)
    careers_url: Mapped[str | None] = mapped_column(Text)
    linkedin_url: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    hq_country: Mapped[str | None] = mapped_column(String(2))
    size_bucket: Mapped[str | None] = mapped_column(Text)
    funding_stage: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'unknown'")
    )
    ai_domains: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    hiring_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'unknown'")
    )
    has_internships: Mapped[bool | None] = mapped_column()
    discovery_score: Mapped[float | None] = mapped_column(Numeric(5, 2))
    priority: Mapped[CompanyPriority] = mapped_column(
        _pg_enum(CompanyPriority, "company_priority"),
        nullable=False,
        server_default=text("'normal'"),
    )
    status: Mapped[CompanyStatus] = mapped_column(
        _pg_enum(CompanyStatus, "company_status"),
        nullable=False,
        server_default=text("'discovered'"),
    )
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queue_paused: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    first_source_key: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    sources: Mapped[list[CompanySource]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    jobs: Mapped[list[Job]] = relationship(back_populates="company", cascade="all, delete-orphan")
    contacts: Mapped[list[Contact]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


class CompanySource(Base):
    __tablename__ = "company_sources"
    __table_args__ = (
        Index(
            "uq_company_sources_source_key_external_id",
            "source_key",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        Index("ix_company_sources_company_id", "company_id"),
        Index("ix_company_sources_last_seen_at", "last_seen_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    source_key: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    raw_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    company: Mapped[Company] = relationship(back_populates="sources")
