"""Work-email enrichment providers (ADR-026).

Each provider is a plugin behind :class:`base.EmailEnrichmentProvider`, registered
via :func:`registry.register`. Importing this package imports every provider module
so registration happens as a side effect.
"""

from __future__ import annotations

from app.integrations.enrichment import (  # noqa: F401
    apollo,
    hunter,
    pattern,
)
