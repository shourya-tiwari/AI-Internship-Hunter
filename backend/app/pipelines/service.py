"""Pipeline use-cases: trigger a stage, read runs, manage providers."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import BadRequestError, NotFoundError
from app.core.pagination import PageParams
from app.core.responses import PageMeta
from app.domains.settings.service import SettingsService
from app.integrations.sources.registry import all_keys, build
from app.pipelines.contact_discovery import CONTACT_DISCOVERY_KIND
from app.pipelines.discovery import DISCOVERY_KIND
from app.pipelines.followups import FOLLOWUPS_KIND
from app.pipelines.models import PipelineRun, RunTrigger
from app.pipelines.outreach_gen import OUTREACH_GEN_KIND
from app.pipelines.reply_scan import REPLY_SCAN_KIND
from app.pipelines.reporting import REPORTING_KIND
from app.pipelines.repository import PipelineRunRepository, RunFilters
from app.pipelines.research import RESEARCH_KIND
from app.pipelines.retention import RETENTION_KIND
from app.pipelines.schemas import (
    PipelineRunRead,
    ProviderInfo,
    ProviderPatch,
)

_STAGE_KINDS = {
    "discovery": DISCOVERY_KIND,
    "research": RESEARCH_KIND,
    "contact-discovery": CONTACT_DISCOVERY_KIND,
    "outreach-gen": OUTREACH_GEN_KIND,
    "reply-scan": REPLY_SCAN_KIND,
    "followups": FOLLOWUPS_KIND,
    "daily-report": REPORTING_KIND,
    "retention": RETENTION_KIND,
}


def _to_read(run: PipelineRun) -> PipelineRunRead:
    read = PipelineRunRead.model_validate(run)
    return read


class PipelineService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = PipelineRunRepository(session)
        self._settings = SettingsService(session)

    # -- runs ---------------------------------------------------------------
    def create_run(
        self, stage: str, *, trigger: RunTrigger, correlation_id: str | None
    ) -> PipelineRun:
        kind = _STAGE_KINDS.get(stage)
        if kind is None:
            raise BadRequestError(
                f"stage '{stage}' is not available (supported: {', '.join(_STAGE_KINDS)})"
            )
        return self._repo.create(kind=kind, trigger=trigger.value, correlation_id=correlation_id)

    def get_run(self, run_id: uuid.UUID) -> PipelineRunRead:
        run = self._repo.get(run_id)
        if run is None:
            raise NotFoundError(f"no pipeline run with id {run_id}")
        return _to_read(run)

    def list_runs(
        self, filters: RunFilters, params: PageParams
    ) -> tuple[list[PipelineRunRead], PageMeta]:
        runs, meta = self._repo.list_page(filters, params)
        return [_to_read(r) for r in runs], meta

    def cancel_run(self, run_id: uuid.UUID) -> PipelineRunRead:
        run = self._repo.get(run_id)
        if run is None:
            raise NotFoundError(f"no pipeline run with id {run_id}")
        self._repo.cancel(run)
        return _to_read(run)

    # -- providers --------------------------------------------------------------
    def list_providers(self) -> list[ProviderInfo]:
        settings_map = self._settings.get_effective_map()
        enabled: set[str] = set(settings_map.get("providers.enabled", []))
        config_all: dict[str, Any] = settings_map.get("providers.config", {}) or {}
        last_runs = self._repo.last_stage_per_provider()

        infos: list[ProviderInfo] = []
        for key in all_keys():
            provider = build(key)
            cfg = dict(config_all.get(key, {}))
            stage = last_runs.get(key)
            infos.append(
                ProviderInfo(
                    key=key,
                    kind=provider.kind,
                    enabled=key in enabled,
                    requires_config=list(provider.requires_config),
                    configured=provider.is_configured(cfg),
                    config=cfg,
                    last_run=(
                        {
                            "status": stage.status,
                            "stats": stage.stats,
                            "error": stage.error,
                            "at": stage.started_at.isoformat(),
                        }
                        if stage
                        else None
                    ),
                )
            )
        return infos

    def patch_provider(self, key: str, patch: ProviderPatch) -> ProviderInfo:
        if key not in all_keys():
            raise NotFoundError(f"unknown provider '{key}'")
        settings_map = self._settings.get_effective_map()
        updates: dict[str, object] = {}

        if patch.enabled is not None:
            enabled = list(settings_map.get("providers.enabled", []))
            if patch.enabled and key not in enabled:
                enabled.append(key)
            elif not patch.enabled and key in enabled:
                enabled.remove(key)
            updates["providers.enabled"] = sorted(set(enabled))

        if patch.config is not None:
            config_all = dict(settings_map.get("providers.config", {}) or {})
            config_all[key] = patch.config
            updates["providers.config"] = config_all

        if updates:
            self._settings.apply(updates)
        return next(p for p in self.list_providers() if p.key == key)
