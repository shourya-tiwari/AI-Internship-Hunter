"""Deterministic offline LLM (ADR-025).

Used automatically when no API keys are configured or ``AI_OFFLINE=true`` - so
``docker compose up``, the CLI, and CI all work without network or spend. It
returns schema-valid JSON for the known research prompts (keyed off a
``purpose:<name>`` marker the templates embed) so the whole pipeline can be
exercised end to end.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from app.integrations.llm.base import LLMResult, LLMUsage

_PURPOSE_RE = re.compile(r"purpose:\s*([a-z_]+)", re.IGNORECASE)
_NAME_RE = re.compile(r"company(?:\s+name)?:\s*(.+)", re.IGNORECASE)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:8]


class EchoLLMProvider:
    name = "echo"
    key = "echo"

    @property
    def configured(self) -> bool:
        return True

    async def complete(
        self,
        *,
        prompt: str,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResult:
        purpose_match = _PURPOSE_RE.search(prompt)
        purpose = purpose_match.group(1).lower() if purpose_match else "research"
        name_match = _NAME_RE.search(prompt)
        company = name_match.group(1).strip().splitlines()[0] if name_match else "the company"
        tag = _digest(prompt)

        if purpose == "why_company":
            body: dict[str, Any] = {
                "bullets": [
                    f"[offline] {company} works in an area matching your target AI domains.",
                    f"[offline] Recent hiring ({tag}) suggests room for an intern to ship work.",
                    "[offline] Placeholder rationale - configure OPENAI_API_KEY for real output.",
                ],
                "confidence": 0.1,
            }
        else:
            body = {
                "overview": {
                    "what_they_build": f"[offline] Summary of {company} ({tag}).",
                    "industry": "artificial intelligence",
                    "products": [f"{company} platform"],
                },
                "technical": {
                    "ai_focus": "[offline] applied machine learning",
                    "technologies": ["python", "pytorch"],
                    "products": [f"{company} platform"],
                    "stack": ["python", "postgres"],
                },
                "hiring_intel": {
                    "internship_openings": ["[offline] see tracked jobs"],
                    "recent_hiring": "[offline] unknown",
                    "growth": "[offline] unknown",
                },
                "business_intel": {
                    "funding": "[offline] unknown",
                    "investors": [],
                    "recent_news": [],
                    "growth": "[offline] unknown",
                },
                "candidate_fit": {
                    "summary": f"[offline] {company} plausibly fits your profile.",
                    "match_points": ["works in AI/ML"],
                    "gaps": ["offline mode - no real analysis"],
                },
                "why_this_company": {
                    "bullets": [
                        f"[offline] {company} operates in your target space.",
                        "[offline] Configure an LLM API key for a grounded rationale.",
                    ]
                },
                "sources": [],
                "confidence": 0.1,
            }

        content = json.dumps(body)
        # Rough token accounting so the ledger and budget logic have something to chew on.
        usage = LLMUsage(
            input_tokens=max(1, len(prompt) // 4),
            output_tokens=max(1, len(content) // 4),
            cost_usd=0.0,
        )
        return LLMResult(content=content, model=f"echo:{model}", usage=usage, finish_reason="stop")
