"""People-finding providers for contact discovery (ADR-026).

Each provider is a plugin behind :class:`base.ContactSourceProvider`, registered via
:func:`registry.register`. Importing this package imports every provider module so
registration is a side effect.
"""

from __future__ import annotations

from app.integrations.contacts import (  # noqa: F401
    job_postings,
    site_pages,
)
