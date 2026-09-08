"""Fake ``LLMProvider`` implementations for tests - no network, deterministic."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

from app.integrations.llm.base import LLMResult, LLMUsage

VALID_RESEARCH: dict[str, Any] = {
    "overview": {"what_they_build": "an AI platform", "industry": "ai", "products": ["core"]},
    "technical": {
        "ai_focus": "llm agents",
        "technologies": ["python"],
        "products": ["core"],
        "stack": ["python", "postgres"],
    },
    "hiring_intel": {"internship_openings": ["ML Intern"], "recent_hiring": "yes", "growth": "up"},
    "business_intel": {
        "funding": "seed",
        "investors": ["YC"],
        "recent_news": ["raised a round"],
        "growth": "up",
    },
    "candidate_fit": {"summary": "good fit", "match_points": ["llm"], "gaps": ["none"]},
    "why_this_company": {"bullets": ["They build LLM agents (per careers page)."]},
    "sources": [{"url": "https://acme.ai", "title": "Acme", "used_for": "overview"}],
    "confidence": 0.8,
}

VALID_WHY: dict[str, Any] = {
    "bullets": ["They ship LLM agents.", "They hire interns onto product teams."],
    "confidence": 0.7,
}


class FakeLLMProvider:
    """Returns canned JSON. ``by_purpose`` is inferred from a ``purpose:<x>`` marker."""

    name = "fake"

    def __init__(
        self,
        *,
        research: Any = None,
        why_company: Any = None,
        default: Any = None,
    ) -> None:
        self._map = {
            "research": research if research is not None else VALID_RESEARCH,
            "why_company": why_company if why_company is not None else VALID_WHY,
        }
        self._default = default if default is not None else VALID_RESEARCH
        self.calls: list[str] = []

    async def complete(
        self,
        *,
        prompt: str,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResult:
        self.calls.append(prompt)
        purpose = "research"
        for key in self._map:
            if f"purpose: {key}" in prompt or f"purpose:{key}" in prompt:
                purpose = key
                break
        payload = self._map.get(purpose, self._default)
        content = payload if isinstance(payload, str) else json.dumps(payload)
        return LLMResult(
            content=content,
            model=model,
            usage=LLMUsage(input_tokens=100, output_tokens=50),
            finish_reason="stop",
        )


class ScriptedProvider:
    """Yields a fixed sequence of results/exceptions - one per ``complete`` call."""

    def __init__(self, name: str, script: Sequence[LLMResult | Exception | Callable[[], Any]]):
        self.name = name
        self._script = list(script)
        self._i = 0
        self.calls = 0

    async def complete(self, **_: Any) -> LLMResult:
        self.calls += 1
        item = self._script[min(self._i, len(self._script) - 1)]
        self._i += 1
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item()
        assert isinstance(item, LLMResult)
        return item


def ok_result(model: str = "m", content: str = "{}") -> LLMResult:
    return LLMResult(content=content, model=model, usage=LLMUsage(input_tokens=10, output_tokens=5))
