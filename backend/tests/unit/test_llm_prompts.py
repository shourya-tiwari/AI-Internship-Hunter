"""Unit tests for prompt template loading + version resolution."""

from __future__ import annotations

import pytest

from app.integrations.llm.prompts import (
    ACTIVE_PROMPTS,
    PromptNotFoundError,
    get,
    load,
    resolve_version,
)


def test_active_templates_exist_and_carry_purpose_marker() -> None:
    for purpose, version in ACTIVE_PROMPTS.items():
        template = load(version)
        assert f"purpose: {purpose}" in template.text.lower()


def test_render_replaces_placeholders_and_leaves_json_braces() -> None:
    rendered = get("research").render(
        company_name="Acme", ai_domains="llm", profile="p", context="c", repair_note=""
    )
    assert "Acme" in rendered
    assert '"overview"' in rendered  # JSON single-brace example survived
    assert "{{context}}" not in rendered


def test_settings_override_selects_alternate_version() -> None:
    assert resolve_version("research", {"research": "research_v1"}) == "research_v1"


def test_unknown_purpose_raises() -> None:
    with pytest.raises(PromptNotFoundError):
        resolve_version("nope")


def test_unknown_template_raises() -> None:
    with pytest.raises(PromptNotFoundError):
        load("research_v999")
