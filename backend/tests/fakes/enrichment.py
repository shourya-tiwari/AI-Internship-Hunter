"""Offline fakes for the contact-discovery integration layer."""

from __future__ import annotations

from collections.abc import AsyncIterator

from app.integrations.contacts.base import (
    BaseContactProvider,
    ContactCandidate,
    ContactDiscoveryContext,
)
from app.integrations.enrichment.base import (
    BaseEnrichmentProvider,
    EmailCandidate,
    EnrichmentQuery,
)
from app.integrations.enrichment.verify import VerificationResult


class FakeContactProvider(BaseContactProvider):
    """Yields a fixed list of :class:`ContactCandidate` regardless of context."""

    key = "fake_people"
    requires_config: tuple[str, ...] = ()

    def __init__(self, candidates: list[ContactCandidate], *, key: str = "fake_people") -> None:
        self.key = key
        self._candidates = candidates
        self.calls = 0

    def is_configured(self, _config: dict) -> bool:
        return True

    async def discover(self, ctx: ContactDiscoveryContext) -> AsyncIterator[ContactCandidate]:
        self.calls += 1
        for candidate in self._candidates:
            yield candidate


class FakeEnrichmentProvider(BaseEnrichmentProvider):
    """Maps ``full_name`` -> list of candidate dicts."""

    key = "fake_enrich"
    requires_config: tuple[str, ...] = ()

    def __init__(
        self, by_name: dict[str, list[EmailCandidate]], *, key: str = "fake_enrich"
    ) -> None:
        self.key = key
        self._by_name = by_name
        self.calls: list[str] = []

    def is_configured(self, _config: dict) -> bool:
        return True

    async def find_emails(self, query: EnrichmentQuery) -> AsyncIterator[EmailCandidate]:
        self.calls.append(query.full_name)
        for candidate in self._by_name.get(query.full_name, []):
            yield candidate


class FakeEmailVerifier:
    """Deterministic verifier: ``by_email`` maps an address to a status string."""

    def __init__(
        self, by_email: dict[str, str] | None = None, *, default: str = "unverified"
    ) -> None:
        self._by_email = by_email or {}
        self._default = default
        self.checked: list[str] = []

    async def verify(self, email: str) -> VerificationResult:
        self.checked.append(email)
        status = self._by_email.get(email.lower(), self._default)
        method = "smtp" if status in ("deliverable", "invalid") else "mx"
        return VerificationResult.now(status=status, method=method)
