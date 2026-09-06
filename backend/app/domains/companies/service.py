"""Companies use-cases: create (with dedup), read, list, update, soft-delete."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dedup import normalize_domain, normalize_linkedin_url, slugify
from app.core.errors import ConflictError, NotFoundError
from app.core.pagination import PageParams
from app.core.responses import PageMeta
from app.domains.companies.models import Company
from app.domains.companies.repository import CompanyFilters, CompanyRepository
from app.domains.companies.schemas import (
    CompanyCounts,
    CompanyCreate,
    CompanyRead,
    CompanyUpdate,
)
from app.domains.suppression.models import SuppressionReason
from app.domains.suppression.service import SuppressionService

_ZERO_COUNTS = CompanyCounts(jobs=0, internships=0, contacts=0, contacts_with_email=0)


class CompanyService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = CompanyRepository(session)
        self._suppression = SuppressionService(session)

    # -- reads --------------------------------------------------------------
    def get(self, company_id: uuid.UUID) -> CompanyRead:
        company = self._repo.get(company_id)
        if company is None:
            raise NotFoundError(f"no company with id {company_id}")
        counts = self._repo.counts_for([company.id])[company.id]
        return _to_read(company, counts)

    def list(
        self, filters: CompanyFilters, params: PageParams
    ) -> tuple[list[CompanyRead], PageMeta]:
        companies, meta = self._repo.list_page(filters, params)
        counts = self._repo.counts_for([c.id for c in companies])
        return [_to_read(c, counts[c.id]) for c in companies], meta

    # -- writes -----------------------------------------------------------------
    def create(self, payload: CompanyCreate) -> CompanyRead:
        normalized_domain = payload.domain or (str(payload.website) if payload.website else None)
        domain = normalize_domain(normalized_domain)
        linkedin = normalize_linkedin_url(payload.linkedin_url)

        duplicate = self._repo.find_duplicate(
            name=payload.name, domain=domain, linkedin_url=payload.linkedin_url
        )
        if duplicate is not None:
            raise ConflictError(
                f"a company matching '{payload.name}' already exists",
                extra={"existing_id": str(duplicate.id), "resource": "company"},
            )

        company = Company(
            name=payload.name.strip(),
            slug=self._unique_slug(payload.name),
            domain=domain,
            website=str(payload.website) if payload.website else None,
            careers_url=str(payload.careers_url) if payload.careers_url else None,
            linkedin_url=linkedin,
            location=payload.location,
            hq_country=payload.hq_country,
            size_bucket=payload.size_bucket,
            funding_stage=payload.funding_stage,
            ai_domains=payload.ai_domains,
            hiring_status=payload.hiring_status,
            has_internships=payload.has_internships,
            priority=payload.priority,
            status=payload.status,
            notes=payload.notes,
            first_source_key=payload.source_key,
        )
        try:
            self._repo.add(company)
            self._repo.add_source(company, source_key=payload.source_key, url=company.website)
        except IntegrityError as exc:
            self._session.rollback()
            raise ConflictError("a company with this domain already exists") from exc
        return _to_read(company, _ZERO_COUNTS)

    def update(self, company_id: uuid.UUID, payload: CompanyUpdate) -> CompanyRead:
        company = self._repo.get(company_id)
        if company is None:
            raise NotFoundError(f"no company with id {company_id}")

        data = payload.model_dump(exclude_unset=True)
        if "website" in data and data["website"] is not None:
            data["website"] = str(data["website"])
        if "careers_url" in data and data["careers_url"] is not None:
            data["careers_url"] = str(data["careers_url"])
        if "linkedin_url" in data:
            data["linkedin_url"] = normalize_linkedin_url(data["linkedin_url"])
        if "domain" in data:
            data["domain"] = normalize_domain(data["domain"])

        for field, value in data.items():
            setattr(company, field, value)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise ConflictError("another company already uses that domain") from exc

        counts = self._repo.counts_for([company.id])[company.id]
        return _to_read(company, counts)

    def delete(self, company_id: uuid.UUID, *, suppress: bool = False) -> None:
        company = self._repo.get(company_id)
        if company is None:
            raise NotFoundError(f"no company with id {company_id}")
        company.deleted_at = datetime.now(UTC)
        if suppress and company.domain:
            self._suppression.suppress_domain(company.domain, SuppressionReason.MANUAL)
        self._session.flush()

    # -- helpers --------------------------------------------------------------
    def _unique_slug(self, name: str) -> str:
        base = slugify(name)
        candidate = base
        suffix = 2
        while self._repo.slug_exists(candidate):
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate


def _to_read(company: Company, counts: CompanyCounts) -> CompanyRead:
    read = CompanyRead.model_validate(company)
    read.counts = counts
    return read
