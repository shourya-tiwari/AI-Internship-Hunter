"""Email-enrichment provider registry (ADR-026).

Mirrors ``integrations/sources/registry``. The enabled set lives in
``settings["contacts.enrichment_providers"]`` and per-provider config in
``settings["providers.config"][<key>]`` (both UI-editable). Adding a provider later
is a new file + a config entry, with no pipeline change.
"""

from __future__ import annotations

from typing import Any

from app.integrations.enrichment.base import BaseEnrichmentProvider

_REGISTRY: dict[str, type[BaseEnrichmentProvider]] = {}


def register[P: type[BaseEnrichmentProvider]](cls: P) -> P:
    if not cls.key:
        raise ValueError(f"{cls.__name__} must set a non-empty `key`")
    _REGISTRY[cls.key] = cls
    return cls


def all_keys() -> list[str]:
    return sorted(_REGISTRY)


def get_class(key: str) -> type[BaseEnrichmentProvider]:
    try:
        return _REGISTRY[key]
    except KeyError:
        raise KeyError(f"unknown enrichment provider '{key}'") from None


def build(key: str) -> BaseEnrichmentProvider:
    return get_class(key)()


def enabled_providers(
    settings_map: dict[str, Any], *, only: list[str] | None = None
) -> list[BaseEnrichmentProvider]:
    enabled: list[str] = list(
        settings_map.get("contacts.enrichment_providers", ["pattern"]) or ["pattern"]
    )
    if only is not None:
        enabled = [k for k in enabled if k in only]
    config_all: dict[str, Any] = settings_map.get("providers.config", {}) or {}

    result: list[BaseEnrichmentProvider] = []
    for key in enabled:
        if key not in _REGISTRY:
            continue
        provider = build(key)
        if provider.requires_config and not provider.is_configured(config_all.get(key, {})):
            continue
        result.append(provider)
    return result


def provider_config(settings_map: dict[str, Any], key: str) -> dict[str, Any]:
    return dict((settings_map.get("providers.config", {}) or {}).get(key, {}))
