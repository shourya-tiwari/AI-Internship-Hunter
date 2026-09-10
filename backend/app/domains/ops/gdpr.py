"""GDPR data-subject flows (M11, ADR-034, docs/compliance.md).

Keyed by email address (the only PII the system holds about a third party):

* :meth:`export` - everything the system stores about that address, for a
  Subject Access Request.
* :meth:`erase` - hard-delete every ``contacts`` row with that email (across
  companies) and add an ``opt_out`` / ``gdpr`` suppression entry so re-discovery
  can never re-add them. The suppression row is the one artefact deliberately
  **kept** - it holds only the hashed-in-spirit address and is what enforces the
  erasure going forward.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.domains.contacts.models import Contact
from app.domains.outreach.models import OutreachMessage
from app.domains.suppression.models import SuppressionEntry, SuppressionReason
from app.domains.suppression.service import SuppressionService
from app.domains.threads.models import Thread

logger = get_logger(__name__)


class GdprService:
    def __init__(self, session: Session) -> None:
        self._s = session

    def _contacts(self, email: str) -> list[Contact]:
        return list(
            self._s.scalars(
                select(Contact).where(Contact.email == email)  # CITEXT - case-insensitive
            )
        )

    def export(self, email: str) -> dict[str, Any]:
        email = email.strip().lower()
        contacts = self._contacts(email)
        contact_ids = [c.id for c in contacts]
        company_ids = {c.company_id for c in contacts}

        messages = (
            list(
                self._s.scalars(
                    select(OutreachMessage).where(OutreachMessage.contact_id.in_(contact_ids))
                )
            )
            if contact_ids
            else []
        )
        threads = (
            list(self._s.scalars(select(Thread).where(Thread.contact_id.in_(contact_ids))))
            if contact_ids
            else []
        )
        suppression = list(
            self._s.scalars(
                select(SuppressionEntry).where(
                    SuppressionEntry.value.in_([email, f"@{email.split('@')[-1]}"])
                )
            )
        )
        return {
            "email": email,
            "generated_at": datetime.now(UTC),
            "contacts": [
                {
                    "id": str(c.id),
                    "company_id": str(c.company_id),
                    "full_name": c.full_name,
                    "role_title": c.role_title,
                    "email": c.email,
                    "email_status": c.email_status,
                    "linkedin_url": c.linkedin_url,
                    "provenance": c.provenance,
                    "created_at": c.created_at.isoformat(),
                }
                for c in contacts
            ],
            "outreach_messages": [
                {
                    "id": str(m.id),
                    "type": m.type,
                    "status": m.status,
                    "subject": m.subject,
                    "created_at": m.created_at.isoformat(),
                }
                for m in messages
            ],
            "threads": [
                {
                    "id": str(t.id),
                    "status": t.status,
                    "sentiment": t.sentiment,
                    "created_at": t.created_at.isoformat(),
                }
                for t in threads
            ],
            "suppression": [
                {"value": s.value, "kind": s.kind, "reason": s.reason} for s in suppression
            ],
            "company_ids": [str(cid) for cid in company_ids],
        }

    def erase(
        self, email: str, *, reason: SuppressionReason = SuppressionReason.GDPR
    ) -> dict[str, Any]:
        email = email.strip().lower()
        contacts = self._contacts(email)
        SuppressionService(self._s).suppress_email(email, reason)
        for contact in contacts:
            self._s.delete(contact)
        self._s.flush()
        logger.warning("gdpr_erased", email=email, contacts=len(contacts))
        return {"email": email, "contacts_deleted": len(contacts), "suppressed": True}
