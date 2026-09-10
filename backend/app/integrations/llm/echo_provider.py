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
        elif purpose == "reply_draft":
            body = {
                "subject": f"Re: Internship at {company}",
                "body": (
                    f"[offline] Thanks for the reply! Happy to share more or set up a quick call "
                    f"about contributing at {company} ({tag}). Configure OPENAI_API_KEY for a "
                    "real draft."
                ),
                "why_this_company": [],
                "talking_points": ["[offline] no real analysis in offline mode"],
            }
        elif purpose.startswith("outreach_"):
            is_linkedin = purpose == "outreach_linkedin"
            body = {
                "subject": "" if is_linkedin else f"Internship - contributing at {company}",
                "body": (
                    f"[offline] Hi, I've been following {company}'s work ({tag}) and would love "
                    "to help as an intern. Configure OPENAI_API_KEY for a real draft. "
                    "If you'd rather I not follow up, just reply STOP."
                ),
                "why_this_company": [f"[offline] {company} matches your target space."],
                "talking_points": ["[offline] no real analysis in offline mode"],
            }
        elif purpose == "personalization_score":
            checks = [
                {"label": "mentions_product", "passed": True},
                {"label": "mentions_ai_domain", "passed": True},
                {"label": "mentions_recipient_role", "passed": False},
                {"label": "references_specific_fact", "passed": True},
                {"label": "specific_contribution", "passed": False},
                {"label": "right_length_and_tone", "passed": True},
                {"label": "has_clear_ask", "passed": True},
                {"label": "has_opt_out", "passed": True},
            ]
            passed = sum(1 for c in checks if c["passed"])
            body = {
                "score": round(100 * passed / len(checks)),
                "checks": checks,
                "notes": "[offline] deterministic stub score",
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
