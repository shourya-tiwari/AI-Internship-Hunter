"""Contacts use-cases: create (classify + dedup), read, list, update, hard-delete."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dedup import normalize_linkedin_url
from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.pagination import PageParams
from app.core.responses import PageMeta
from app.domains.companies.models import Company
from app.domains.contacts.classification import classify_role
from app.domains.contacts.discovery import (
    ContactIngest,
    ContactIngestResult,
    choose_email,
    merge_candidates,
    score_contact,
)
from app.domains.contacts.enums import (
    DECISION_MAKER_ROLES,
    EMAIL_SOURCES,
    EmailStatus,
    ReviewStatus,
    RoleCategory,
)
from app.domains.contacts.models import Contact
from app.domains.contacts.repository import ContactFilters, ContactRepository
from app.domains.contacts.schemas import ContactCreate, ContactRead, ContactUpdate
from app.domains.suppression.models import SuppressionReason
from app.domains.suppression.service import SuppressionService

_EMAIL_SOURCES = frozenset(EMAIL_SOURCES)


def _clean_name(full_name: str) -> str:
    """Collapse whitespace so the same-name unique index behaves predictably."""
    return " ".join(full_name.split())


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _merge_provenance(
    existing: list[dict[str, object]], incoming: list[dict[str, object]]
) -> list[dict[str, object]]:
    seen = {(str(p.get("source_key")), str(p.get("url") or "")) for p in existing}
    out = list(existing)
    for entry in incoming:
        key = (str(entry.get("source_key")), str(entry.get("url") or ""))
        if key not in seen:
            seen.add(key)
            out.append({**entry, "seen_at": entry.get("seen_at") or datetime.now(UTC).isoformat()})
    return out[:20]


def _as_float(value: object, default: float = 0.0) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _top_confidence(provenance: Sequence[Mapping[str, object]]) -> float:
    return max((_as_float(entry.get("confidence")) for entry in provenance), default=0.0)


def _drop_suppressed(
    candidates: Sequence[Mapping[str, object]], is_suppressed: Callable[[str], bool]
) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for row in candidates:
        email = str(row.get("email", "")).strip().lower()
        if email and not is_suppressed(email):
            out.append({**row, "email": email})
    return out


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

    # -- discovery ingest (M4) --------------------------------------------------
    def ingest(self, data: ContactIngest) -> ContactIngestResult:
        """Upsert a contact found by the contact-discovery pipeline.

        Never raises on a duplicate: an existing contact is enriched - blank
        fields filled, provenance + email candidates merged, the best verified
        email (re-)promoted - and operator edits are preserved. Compliance rules
        (no guessed email promoted, suppression, EU/UK review gate) are applied
        here. See ``docs/compliance.md``.
        """
        full_name = _clean_name(data.full_name)
        classification = classify_role(data.role_title)
        role_category = data.role_category or classification.role_category
        seniority = data.seniority or classification.seniority
        first_name, last_name = _split_name(full_name)
        linkedin = normalize_linkedin_url(data.linkedin_url)

        candidates = _drop_suppressed(data.email_candidates, self._suppression.is_suppressed)
        probe_email = str(candidates[0]["email"]) if candidates else None
        contact = self._repo.find_duplicate(
            company_id=data.company_id,
            full_name=full_name,
            linkedin_url=data.linkedin_url,
            email=probe_email,
        )
        created = contact is None
        if contact is None:
            contact = Contact(
                company_id=data.company_id,
                full_name=full_name,
                first_name=first_name,
                last_name=last_name,
                role_title=data.role_title,
                role_category=role_category,
                seniority=seniority,
                is_decision_maker=role_category in DECISION_MAKER_ROLES,
                linkedin_url=linkedin,
                github_url=data.github_url,
                discovery_source=data.discovery_source,
                email_candidates=[],
                provenance=[],
                review_status=(
                    ReviewStatus.REVIEW_REQUIRED if data.review_required else ReviewStatus.OK
                ),
            )
            self._repo.add(contact)
        else:
            if not contact.role_title and data.role_title:
                contact.role_title = data.role_title
                if contact.role_category == RoleCategory.OTHER:
                    contact.role_category = role_category
                    contact.is_decision_maker = role_category in DECISION_MAKER_ROLES
            if not contact.linkedin_url and linkedin:
                contact.linkedin_url = linkedin
            if not contact.github_url and data.github_url:
                contact.github_url = data.github_url
            if not contact.discovery_source and data.discovery_source:
                contact.discovery_source = data.discovery_source
            if seniority != "unknown" and contact.seniority == "unknown":
                contact.seniority = seniority
            if data.review_required and contact.review_status == ReviewStatus.OK:
                contact.review_status = ReviewStatus.REVIEW_REQUIRED

        contact.provenance = _merge_provenance(list(contact.provenance or []), data.provenance)
        promoted = self._apply_candidates(contact, candidates)

        contact.discovery_score = max(
            float(contact.discovery_score or 0.0),
            score_contact(
                role_category=role_category,
                seniority=contact.seniority,
                source_confidence=_top_confidence(data.provenance),
                has_email=promoted or contact.email is not None,
                research_signal=data.research_signal,
            ),
        )

        try:
            self._session.flush()
        except IntegrityError:
            self._session.rollback()
            raise
        return ContactIngestResult(
            contact_id=contact.id,
            created=created,
            email_promoted=promoted,
            review_required=contact.review_status == ReviewStatus.REVIEW_REQUIRED,
        )

    def record_verification(
        self, contact_id: uuid.UUID, candidates: Sequence[Mapping[str, object]]
    ) -> ContactRead:
        """Re-run promotion for a contact after a fresh verification pass."""
        contact = self._repo.get(contact_id)
        if contact is None:
            raise NotFoundError(f"no contact with id {contact_id}")
        clean = _drop_suppressed(candidates, self._suppression.is_suppressed)
        self._apply_candidates(contact, clean)
        self._session.flush()
        return ContactRead.model_validate(contact)

    def _apply_candidates(self, contact: Contact, incoming: Sequence[Mapping[str, object]]) -> bool:
        """Merge candidates onto ``contact`` and (re)promote the best usable email.

        Returns whether an email was promoted this call. Never overrides a
        manually-set address.
        """
        merged = merge_candidates(list(contact.email_candidates or []), [dict(c) for c in incoming])
        contact.email_candidates = merged
        if contact.email_source in ("manual", "reply"):
            return False
        chosen = choose_email(
            merged,
            min_confidence=self._min_email_confidence(),
            is_suppressed=self._suppression.is_suppressed,
        )
        if chosen is not None:
            contact.email = chosen.email
            contact.email_source = chosen.source if chosen.source in _EMAIL_SOURCES else "pattern"
            contact.email_status = EmailStatus.VERIFIED
            contact.email_confidence = chosen.confidence
            contact.email_verification_method = chosen.verification_method
            contact.email_verified_at = _parse_ts(chosen.verified_at)
            return True
        if contact.email is None and merged:
            contact.email_status = EmailStatus.GUESSED
        return False

    def _min_email_confidence(self) -> float:
        from app.domains.settings.service import SettingsService

        value = SettingsService(self._session).get_value("contacts.min_email_confidence")
        return _as_float(value, 0.5)

    def _require_company(self, company_id: uuid.UUID) -> None:
        exists = self._session.scalar(
            select(Company.id).where(Company.id == company_id, Company.deleted_at.is_(None))
        )
        if exists is None:
            raise UnprocessableError(
                detail="company_id does not refer to an existing company",
                errors=[{"field": "company_id", "code": "not_found", "message": "unknown company"}],
            )
