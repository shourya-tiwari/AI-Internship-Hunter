"""Shared value types for the discovery pipeline.

Lives in ``core`` because both ``integrations.sources`` (which must not import
domains) and ``domains.companies.scoring`` need the same vocabulary.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class ProfileSnapshot:
    """The parts of the operator profile the scorer and providers care about."""

    target_roles: list[str] = field(default_factory=list)
    target_locations: list[str] = field(default_factory=list)
    target_ai_domains: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)

    @classmethod
    def empty(cls) -> ProfileSnapshot:
        return cls()
