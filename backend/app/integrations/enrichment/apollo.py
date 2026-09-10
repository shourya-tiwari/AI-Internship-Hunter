"""Apollo.io email-enrichment provider - stub (ADR-026, Q4).

Registered behind the same :class:`EmailEnrichmentProvider` interface so it can be
enabled later without touching the pipeline. Until it is implemented it yields
nothing even when configured; enabling it is a no-op that logs once.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from app.core.logging import get_logger
from app.integrations.enrichment.base import BaseEnrichmentProvider, EmailCandidate, EnrichmentQuery
from app.integrations.enrichment.registry import register

logger = get_logger(__name__)


@register
class ApolloProvider(BaseEnrichmentProvider):
    key = "apollo"
    requires_config = ("api_key",)

    async def find_emails(self, query: EnrichmentQuery) -> AsyncIterator[EmailCandidate]:
        logger.info("apollo_provider_stub", detail="Apollo enrichment is not implemented yet")
        for candidate in self._results(query):  # pragma: no cover - always empty for now
            yield candidate

    @staticmethod
    def _results(_query: EnrichmentQuery) -> list[EmailCandidate]:
        return []
