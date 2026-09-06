"""Persistence for the contacts domain."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Select, func, literal, select
from sqlalchemy.orm import Session

from app.core.dedup import DuplicateMatcher, normalize_linkedin_url
from app.core.pagination import PageParams, apply_sort, paginate
from app.core.responses import PageMeta
from app.domains.contacts.enums import EmailStatus, RoleCategory
from app.domains.contacts.models import Contact

_SORTABLE = {
    "full_name": Contact.full_name,
    "created_at": Contact.created_at,
    "updated_at": Contact.updated_at,
    "role_category": Contact.role_category,
    "discovery_score": Contact.discovery_score,
}


@dataclass(slots=True)
class ContactFilters:
    q: str | None = None
    company_id: uuid.UUID | None = None
    role_category: RoleCategory | None = None
    email_status: EmailStatus | None = None
    is_decision_maker: bool | None = None
    has_email: bool | None = None


class ContactRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, contact_id: uuid.UUID, *, include_deleted: bool = False) -> Contact | None:
        stmt = select(Contact).where(Contact.id == contact_id)
        if not include_deleted:
            stmt = stmt.where(Contact.deleted_at.is_(None))
        return self._session.scalars(stmt).first()

    def _base_query(self, filters: ContactFilters) -> Select[tuple[Contact]]:
        stmt = select(Contact).where(Contact.deleted_at.is_(None))
        if filters.company_id is not None:
            stmt = stmt.where(Contact.company_id == filters.company_id)
        if filters.q:
            like = f"%{filters.q.strip()}%"
            stmt = stmt.where(Contact.full_name.ilike(like))
        if filters.role_category is not None:
            stmt = stmt.where(Contact.role_category == filters.role_category)
        if filters.email_status is not None:
            stmt = stmt.where(Contact.email_status == filters.email_status)
        if filters.is_decision_maker is not None:
            stmt = stmt.where(Contact.is_decision_maker.is_(filters.is_decision_maker))
        if filters.has_email is not None:
            stmt = stmt.where(
                Contact.email.is_not(None) if filters.has_email else Contact.email.is_(None)
            )
        return stmt

    def list_page(
        self, filters: ContactFilters, params: PageParams
    ) -> tuple[list[Contact], PageMeta]:
        stmt = apply_sort(self._base_query(filters), params.sort or "-created_at", _SORTABLE)
        return paginate(self._session, stmt, params)

    def count_by_company(self, company_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not company_ids:
            return {}
        rows = self._session.execute(
            select(Contact.company_id, func.count())
            .where(Contact.company_id.in_(company_ids), Contact.deleted_at.is_(None))
            .group_by(Contact.company_id)
        ).all()
        return {company_id: count for company_id, count in rows}  # noqa: C416 - Row unpacking

    def find_duplicate(
        self,
        *,
        company_id: uuid.UUID,
        full_name: str,
        linkedin_url: str | None,
        email: str | None,
    ) -> Contact | None:
        matcher = DuplicateMatcher(self._session)
        alive = Contact.deleted_at.is_(None)
        normalized_li = normalize_linkedin_url(linkedin_url)
        if normalized_li:
            hit = matcher.exact(Contact, Contact.linkedin_url == normalized_li, extra=alive)
            if hit:
                return hit
        if email:
            hit = matcher.exact(
                Contact, func.lower(Contact.email) == email.strip().lower(), extra=alive
            )
            if hit:
                return hit
        # Mirror the DB partial-unique index expression exactly.
        name_key = func.lower(func.immutable_unaccent(Contact.full_name))
        return matcher.exact(
            Contact,
            Contact.company_id == company_id,
            name_key == func.lower(func.immutable_unaccent(literal(full_name.strip()))),
            extra=alive,
        )

    def add(self, contact: Contact) -> Contact:
        self._session.add(contact)
        self._session.flush()
        return contact
