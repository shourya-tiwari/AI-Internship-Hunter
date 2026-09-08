"""Unit tests for research output parsing / leniency + JSON extraction."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.domains.research.schemas import ResearchOutput, WhyCompanyOutput
from app.integrations.llm.echo_provider import EchoLLMProvider
from app.pipelines.research import _extract_json
from tests.fakes.llm import VALID_RESEARCH


def test_extract_json_from_fenced_block() -> None:
    content = 'Sure!\n```json\n{"a": 1}\n```\nhope that helps'
    assert _extract_json(content) == {"a": 1}


def test_extract_json_trims_surrounding_prose() -> None:
    assert _extract_json('blah {"a": 2} tail') == {"a": 2}


def test_extract_json_rejects_non_object() -> None:
    with pytest.raises(ValueError):
        _extract_json("[1, 2, 3]")


def test_research_output_accepts_valid_and_ignores_extra_keys() -> None:
    payload = {**VALID_RESEARCH, "surprise": "ignored"}
    out = ResearchOutput.model_validate(payload)
    assert out.confidence == 0.8
    assert out.technical.stack == ["python", "postgres"]


def test_research_output_defaults_missing_lists() -> None:
    minimal = {
        "overview": {"what_they_build": "x"},
        "technical": {},
        "hiring_intel": {},
        "business_intel": {},
        "candidate_fit": {},
        "why_this_company": {},
    }
    out = ResearchOutput.model_validate(minimal)
    assert out.sources == []
    assert out.confidence == 0.0


def test_research_output_missing_section_fails() -> None:
    with pytest.raises(ValidationError):
        ResearchOutput.model_validate({"overview": {}})


def test_confidence_is_clamped() -> None:
    out = ResearchOutput.model_validate({**VALID_RESEARCH, "confidence": 5})
    assert out.confidence == 1.0


def test_why_company_requires_a_bullet() -> None:
    with pytest.raises(ValidationError):
        WhyCompanyOutput.model_validate({"bullets": [], "confidence": 0.5})


async def test_echo_provider_returns_schema_valid_research() -> None:
    result = await EchoLLMProvider().complete(prompt="purpose: research\ncompany: Acme", model="x")
    ResearchOutput.model_validate(json.loads(result.content))


async def test_echo_provider_returns_schema_valid_why() -> None:
    result = await EchoLLMProvider().complete(
        prompt="purpose: why_company\ncompany: Acme", model="x"
    )
    WhyCompanyOutput.model_validate(json.loads(result.content))
