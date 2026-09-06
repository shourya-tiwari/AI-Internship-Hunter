"""Suppression-list use-cases.

``suppression`` is a shared supporting module: other domains depend on this service
(not its repository). It has no HTTP surface in M1.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.dedup import normalize_domain
from app.domains.suppression.models import SuppressionKind, SuppressionReason
from app.domains.suppression.repository import SuppressionRepository


class SuppressionService:
    def __init__(self, session: Session) -> None:
        self._repo = SuppressionRepository(session)

    def suppress_email(self, email: str, reason: SuppressionReason) -> None:
        self._repo.add(email, SuppressionKind.EMAIL, reason)

    def suppress_domain(self, domain_or_url: str, reason: SuppressionReason) -> None:
        normalized = normalize_domain(domain_or_url)
        if normalized:
            self._repo.add(f"@{normalized}", SuppressionKind.DOMAIN, reason)

    def is_suppressed(self, email: str) -> bool:
        if self._repo.contains(email):
            return True
        _, _, domain = email.partition("@")
        return bool(domain) and self._repo.contains(f"@{domain.lower()}")
