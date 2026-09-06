"""Settings use-cases: read the effective map, apply partial updates."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.domains.settings.defaults import DEFAULT_SETTINGS
from app.domains.settings.repository import SettingsRepository
from app.domains.settings.schemas import SettingsResponse


class SettingsService:
    def __init__(self, session: Session) -> None:
        self._repo = SettingsRepository(session)

    def get_effective_map(self) -> dict[str, Any]:
        """Defaults with database overrides applied on top."""
        merged = dict(DEFAULT_SETTINGS)
        merged.update(self._repo.all_as_dict())
        return merged

    def get_grouped(self) -> SettingsResponse:
        groups: dict[str, dict[str, Any]] = {}
        for key, value in sorted(self.get_effective_map().items()):
            group, _, leaf = key.partition(".")
            groups.setdefault(group, {})[leaf or key] = value
        return SettingsResponse(groups=groups)

    def apply(self, updates: dict[str, Any], *, updated_by: str = "user") -> SettingsResponse:
        for key, value in updates.items():
            self._repo.upsert(key, value, updated_by)
        return self.get_grouped()

    def get_value(self, key: str) -> Any:
        return self.get_effective_map().get(key)
