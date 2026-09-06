"""Request/response schemas for the settings domain."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.domains.settings.defaults import KNOWN_PREFIXES


class SettingsPatch(BaseModel):
    """Partial update: a flat mapping of dotted keys to new values.

    Example: ``{"sending.daily_cap": 40, "sending.global_paused": true}``.
    """

    updates: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _accept_flat_body(cls, data: Any) -> Any:
        # Allow the raw flat object as the body, not just {"updates": {...}}.
        if isinstance(data, dict) and "updates" not in data:
            return {"updates": data}
        return data

    @model_validator(mode="after")
    def _validate_keys(self) -> SettingsPatch:
        if not self.updates:
            raise ValueError("no settings provided")
        unknown = [k for k in self.updates if not k.startswith(KNOWN_PREFIXES)]
        if unknown:
            raise ValueError(f"unknown settings key(s): {', '.join(sorted(unknown))}")
        return self


class SettingsResponse(BaseModel):
    """Settings grouped by their first dotted segment."""

    groups: dict[str, dict[str, Any]]
