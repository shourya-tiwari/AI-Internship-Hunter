"""Provider contract + provider-neutral DTOs.

Providers yield :class:`RawCompany` objects (each carrying its own jobs). They never
touch the database - the discovery pipeline normalizes, deduplicates, scores and
persists. See ARCHITECTURE.md section 5.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

from app.core.discovery import ProfileSnapshot
from app.core.http import PoliteClient

__all__ = [
    "BaseProvider",
    "DiscoveryContext",
    "ProfileSnapshot",
    "ProviderKind",
    "RawCompany",
    "RawJob",
    "SourceProvider",
]

ProviderKind = Literal["ats", "aggregator", "portfolio", "careers", "rss"]


@dataclass(slots=True)
class RawJob:
    title: str
    url: str
    location: str | None = None
    is_remote: bool | None = None
    employment_type: str | None = None
    description: str | None = None
    posted_at: datetime | None = None
    ats_provider: str | None = None
    ats_job_id: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RawCompany:
    """A company observed at a source, plus any jobs seen there."""

    name: str
    source_key: str
    external_id: str | None = None
    source_url: str | None = None
    website: str | None = None
    domain: str | None = None
    careers_url: str | None = None
    linkedin_url: str | None = None
    location: str | None = None
    hq_country: str | None = None
    size_hint: int | None = None  # headcount, if the source reports it
    description: str | None = None
    ai_domain_hints: list[str] = field(default_factory=list)
    tech_hints: list[str] = field(default_factory=list)
    jobs: list[RawJob] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class DiscoveryContext:
    client: PoliteClient
    config: dict[str, Any]
    profile: ProfileSnapshot


@runtime_checkable
class SourceProvider(Protocol):
    key: str
    kind: ProviderKind
    #: settings keys under ``providers.config[<key>]`` this provider needs to do anything.
    requires_config: tuple[str, ...]

    def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]: ...


class BaseProvider:
    """Small convenience base: providers subclass this and implement ``discover``."""

    key: str = ""
    kind: ProviderKind = "ats"
    requires_config: tuple[str, ...] = ()

    def is_configured(self, config: dict[str, Any]) -> bool:
        return all(config.get(k) for k in self.requires_config)

    def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany]:
        raise NotImplementedError(f"{type(self).__name__} must implement discover()")
