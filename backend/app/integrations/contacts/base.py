"""Provider contract for finding *people* at a company (ADR-026).

A :class:`ContactSourceProvider` takes a company (plus grounding text the pipeline
already has) and yields :class:`ContactCandidate` objects with provenance. It never
touches the database and never resolves emails - that is the enrichment layer's job
(:mod:`app.integrations.enrichment`).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from app.core.http import HttpFetcher

__all__ = [
    "BaseContactProvider",
    "CompanyBrief",
    "ContactCandidate",
    "ContactDiscoveryContext",
    "ContactSourceProvider",
]


@dataclass(slots=True)
class CompanyBrief:
    """The company facts a people-finder needs - no ORM objects cross this line."""

    name: str
    domain: str | None = None
    website: str | None = None
    careers_url: str | None = None
    hq_country: str | None = None


@dataclass(slots=True)
class ContactCandidate:
    """One person observed at a source."""

    full_name: str
    role_title: str | None = None
    profile_url: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    email: str | None = None  # only when a public listing exposes one verbatim
    source_key: str = ""
    source_url: str | None = None
    provenance: str | None = None
    confidence: float = 0.5
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ContactDiscoveryContext:
    client: HttpFetcher
    company: CompanyBrief
    config: dict[str, Any] = field(default_factory=dict)
    #: descriptions of the company's tracked jobs (the pipeline supplies these).
    job_texts: list[str] = field(default_factory=list)
    #: a short research summary, when available, for grounding / prioritisation.
    research_summary: str = ""


@runtime_checkable
class ContactSourceProvider(Protocol):
    key: str
    requires_config: tuple[str, ...]

    def discover(self, ctx: ContactDiscoveryContext) -> AsyncIterator[ContactCandidate]: ...


class BaseContactProvider:
    key: str = ""
    requires_config: tuple[str, ...] = ()

    def is_configured(self, config: dict[str, Any]) -> bool:
        return all(config.get(k) for k in self.requires_config)

    def discover(self, ctx: ContactDiscoveryContext) -> AsyncIterator[ContactCandidate]:
        raise NotImplementedError(f"{type(self).__name__} must implement discover()")
