"""Request/response schemas for pipeline control (API_SPEC.md section 4.11)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StageRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    status: str
    stats: dict[str, Any]
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class PipelineRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    trigger: str
    correlation_id: str | None
    status: str
    stats: dict[str, Any]
    error: str | None
    started_at: datetime
    finished_at: datetime | None
    stage_runs: list[StageRunRead] = Field(default_factory=list)


class RunStageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correlation_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)

    @property
    def provider_keys(self) -> list[str] | None:
        value = self.params.get("providers") or self.params.get("provider_keys")
        return [str(v) for v in value] if isinstance(value, list) else None

    @property
    def company_ids(self) -> list[str] | None:
        value = self.params.get("company_ids")
        return [str(v) for v in value] if isinstance(value, list) else None

    @property
    def force(self) -> bool:
        return bool(self.params.get("force"))

    @property
    def report_kinds(self) -> list[str] | None:
        value = self.params.get("kinds")
        return [str(v) for v in value] if isinstance(value, list) else None


class RunTriggerResponse(BaseModel):
    run_id: uuid.UUID
    kind: str
    status: str


class ProviderInfo(BaseModel):
    key: str
    kind: str
    enabled: bool
    requires_config: list[str]
    configured: bool
    config: dict[str, Any]
    last_run: dict[str, Any] | None = None


class ProviderPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    config: dict[str, Any] | None = None
