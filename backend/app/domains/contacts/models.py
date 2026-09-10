"""ORM model for `contacts` (DATABASE.md section 2)."""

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
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.domains.contacts.enums import REVIEW_STATUSES, SENIORITIES, EmailStatus, RoleCategory

if TYPE_CHECKING:
    from app.domains.companies.models import Company

_role_enum = Enum(
    RoleCategory, name="role_category", values_callable=lambda e: [m.value for m in e]
)
_email_status_enum = Enum(
    EmailStatus, name="email_status", values_callable=lambda e: [m.value for m in e]
)


class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (
        CheckConstraint(
            f"seniority IN ({', '.join(repr(v) for v in SENIORITIES)})", name="seniority"
        ),
        CheckConstraint(
            f"review_status IN ({', '.join(repr(v) for v in REVIEW_STATUSES)})",
            name="review_status",
        ),
        Index(
            "uq_contacts_linkedin_url",
            "linkedin_url",
            unique=True,
            postgresql_where=text("linkedin_url IS NOT NULL AND deleted_at IS NULL"),
        ),
        Index(
            "uq_contacts_email",
            "email",
            unique=True,
            postgresql_where=text("email IS NOT NULL AND deleted_at IS NULL"),
        ),
        Index(
            "uq_contacts_company_id_name",
            "company_id",
            text("lower(immutable_unaccent(full_name))"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_contacts_company_id_role_category", "company_id", "role_category"),
        Index("ix_contacts_email_status", "email_status"),
        Index("ix_contacts_review_status", "review_status"),
        Index("ix_contacts_deleted_at", "deleted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    first_name: Mapped[str | None] = mapped_column(Text)
    last_name: Mapped[str | None] = mapped_column(Text)
    role_title: Mapped[str | None] = mapped_column(Text)
    role_category: Mapped[RoleCategory] = mapped_column(
        _role_enum, nullable=False, server_default=text("'other'")
    )
    seniority: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'unknown'"))
    is_decision_maker: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    linkedin_url: Mapped[str | None] = mapped_column(Text)
    github_url: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(CITEXT)
    email_source: Mapped[str | None] = mapped_column(Text)
    email_status: Mapped[EmailStatus] = mapped_column(
        _email_status_enum, nullable=False, server_default=text("'unknown'")
    )
    email_confidence: Mapped[float | None] = mapped_column(Numeric(4, 3))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_verification_method: Mapped[str | None] = mapped_column(Text)
    #: ranked, deduped list of ``{email, provider, confidence, verification_method,
    #: verification_status, verified_at, provenance}`` - the full evidence trail.
    email_candidates: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    #: where the person was found: ``[{source_key, url, note, seen_at}]``.
    provenance: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    discovery_source: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ok'"))
    discovery_score: Mapped[float | None] = mapped_column(Numeric(5, 2))
    notes: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    company: Mapped[Company] = relationship(back_populates="contacts")

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None
