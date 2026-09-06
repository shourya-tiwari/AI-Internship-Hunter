"""Contacts use-cases: create (classify + dedup), read, list, update, hard-delete."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dedup import normalize_linkedin_url
from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.pagination import PageParams
from app.core.responses import PageMeta
from app.domains.companies.models import Company
from app.domains.contacts.classification import classify_role
from app.domains.contacts.enums import DECISION_MAKER_ROLES, EmailStatus
from app.domains.contacts.models import Contact
from app.domains.contacts.repository import ContactFilters, ContactRepository
from app.domains.contacts.schemas import ContactCreate, ContactRead, ContactUpdate
from app.domains.suppression.models import SuppressionReason
from app.domains.suppression.service import SuppressionService


def _clean_name(full_name: str) -> str:
    """Collapse whitespace so the same-name unique index behaves predictably."""
    return " ".join(full_name.split())


def _split_name(full_name: str) -> tuple[str | None, str | None]:
    parts = full_name.split()
    if not parts:
        return None, None
    if len(parts) == 1:
        return parts[0], None
    return parts[0], parts[-1]


class ContactService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = ContactRepository(session)
        self._suppression = SuppressionService(session)

    def get(self, contact_id: uuid.UUID) -> ContactRead:
        contact = self._repo.get(contact_id)
        if contact is None:
            raise NotFoundError(f"no contact with id {contact_id}")
        return ContactRead.model_validate(contact)

    def list(
        self, filters: ContactFilters, params: PageParams
    ) -> tuple[list[ContactRead], PageMeta]:
        contacts, meta = self._repo.list_page(filters, params)
        return [ContactRead.model_validate(c) for c in contacts], meta

    def create(self, payload: ContactCreate) -> ContactRead:
        self._require_company(payload.company_id)

        full_name = _clean_name(payload.full_name)
        classification = classify_role(payload.role_title)
        role_category = payload.role_category or classification.role_category
        seniority = payload.seniority or classification.seniority
        first_name, last_name = _split_name(full_name)

        email = str(payload.email).lower() if payload.email else None
        duplicate = self._repo.find_duplicate(
            company_id=payload.company_id,
            full_name=full_name,
            linkedin_url=payload.linkedin_url,
            email=email,
        )
        if duplicate is not None:
            raise ConflictError(
                f"'{full_name}' is already a contact at this company",
                extra={"existing_id": str(duplicate.id), "resource": "contact"},
            )

        contact = Contact(
            company_id=payload.company_id,
            full_name=full_name,
            first_name=first_name,
            last_name=last_name,
            role_title=payload.role_title,
            role_category=role_category,
            seniority=seniority,
            is_decision_maker=role_category in DECISION_MAKER_ROLES,
            linkedin_url=normalize_linkedin_url(payload.linkedin_url),
            github_url=payload.github_url,
            email=email,
            email_source="manual" if email else None,
            email_status=payload.email_status if email else EmailStatus.UNKNOWN,
        )
        try:
            self._repo.add(contact)
        except IntegrityError as exc:
            self._session.rollback()
            raise ConflictError("a contact with these details already exists") from exc
        return ContactRead.model_validate(contact)

    def update(self, contact_id: uuid.UUID, payload: ContactUpdate) -> ContactRead:
        contact = self._repo.get(contact_id)
        if contact is None:
            raise NotFoundError(f"no contact with id {contact_id}")

        data = payload.model_dump(exclude_unset=True)
        if "linkedin_url" in data:
            data["linkedin_url"] = normalize_linkedin_url(data["linkedin_url"])
        if "email" in data:
            data["email"] = str(data["email"]).lower() if data["email"] else None
        if data.get("full_name"):
            data["full_name"] = _clean_name(data["full_name"])
            data["first_name"], data["last_name"] = _split_name(data["full_name"])
        if "role_category" in data and data["role_category"] is not None:
            data["is_decision_maker"] = data["role_category"] in DECISION_MAKER_ROLES

        for field, value in data.items():
            setattr(contact, field, value)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise ConflictError("another contact already uses those details") from exc
        return ContactRead.model_validate(contact)

    def delete(self, contact_id: uuid.UUID, *, suppress: bool = False) -> None:
        """GDPR hard delete. Optionally suppress the email so it is never re-added."""
        contact = self._repo.get(contact_id, include_deleted=True)
        if contact is None:
            raise NotFoundError(f"no contact with id {contact_id}")
        if suppress and contact.email:
            self._suppression.suppress_email(contact.email, SuppressionReason.GDPR)
        self._session.delete(contact)
        self._session.flush()

    def _require_company(self, company_id: uuid.UUID) -> None:
        exists = self._session.scalar(
            select(Company.id).where(Company.id == company_id, Company.deleted_at.is_(None))
        )
        if exists is None:
            raise UnprocessableError(
                detail="company_id does not refer to an existing company",
                errors=[{"field": "company_id", "code": "not_found", "message": "unknown company"}],
            )
