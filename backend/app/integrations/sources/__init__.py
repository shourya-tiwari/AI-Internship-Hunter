"""Discovery source providers (ADR-008 / ADR-011).

Each provider is a self-contained plugin behind :class:`base.SourceProvider`,
registered via :func:`registry.register`. Importing this package imports every
provider module so registration happens as a side effect.
"""

from __future__ import annotations

from app.integrations.sources import (  # noqa: F401
    ashby,
    careers_page,
    greenhouse,
    lever,
    rss,
    vc_portfolio,
    yc,
)
