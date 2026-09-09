"""Provider contract for work-email discovery (ADR-026).

An :class:`EmailEnrichmentProvider` takes a known person at a known company domain
and yields :class:`EmailCandidate` objects - never touching the database. The
contact-discovery pipeline verifies, ranks, and (per ADR-012) only promotes a
candidate that is independently verified or publicly listed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

__all__ = [
    "BaseEnrichmentProvider",
    "EmailCandidate",
    "EmailEnrichmentProvider",
    "EnrichmentQuery",
    "VerificationMethod",
    "VerificationStatus",
]

VerificationMethod = Literal["none", "syntax", "mx", "smtp", "provider", "public_listing"]
VerificationStatus = Literal["unverified", "invalid", "risky", "deliverable"]


@dataclass(slots=True)
class EnrichmentQuery:
    """Everything a provider needs to look for one person's work email."""

    full_name: str
    domain: str
    first_name: str | None = None
    last_name: str | None = None
    company_name: str | None = None
    role_title: str | None = None
    config: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EmailCandidate:
    """One proposed address plus the evidence behind it.

    ``confidence`` is 0-1. ``verification_*`` are filled by the pipeline's
    :mod:`app.integrations.enrichment.verify` step, not by the provider (except
    ``public_listing`` / ``provider``, which a provider may assert).
    """

    email: str
    provider: str
    confidence: float = 0.5
    verification_method: VerificationMethod = "none"
    verification_status: VerificationStatus = "unverified"
    verified_at: str | None = None
    provenance: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def normalized(self) -> str:
        return self.email.strip().lower()


@runtime_checkable
class EmailEnrichmentProvider(Protocol):
    key: str
    #: keys under ``settings["providers.config"][<key>]`` the provider needs.
    requires_config: tuple[str, ...]

    def find_emails(self, query: EnrichmentQuery) -> AsyncIterator[EmailCandidate]: ...


class BaseEnrichmentProvider:
    """Convenience base: subclass and implement ``find_emails``."""

    key: str = ""
    requires_config: tuple[str, ...] = ()

    def is_configured(self, config: dict[str, Any]) -> bool:
        return all(config.get(k) for k in self.requires_config)

    def find_emails(self, query: EnrichmentQuery) -> AsyncIterator[EmailCandidate]:
        raise NotImplementedError(f"{type(self).__name__} must implement find_emails()")
