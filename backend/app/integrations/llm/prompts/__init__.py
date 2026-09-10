"""Versioned prompt templates + active-version resolution (ADR-010).

Every template file is named ``<purpose>_v<N>.md``. The *active* version per
purpose is the entry in :data:`ACTIVE_PROMPTS`, overridable at runtime by
``settings["ai.prompt_versions"]`` (e.g. ``{"research": "research_v2"}``).

The resolved ``prompt_version`` string is recorded on every ``llm_calls`` and
``company_research`` row and is part of the response-cache key, so bumping a
prompt automatically invalidates its cache. See ``docs/prompts.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_PROMPT_DIR = Path(__file__).parent

#: Default active version per purpose.
ACTIVE_PROMPTS: dict[str, str] = {
    "research": "research_v1",
    "why_company": "why_company_v1",
    "outreach_cold": "outreach_cold_v1",
    "outreach_linkedin": "outreach_linkedin_v1",
    "outreach_followup": "outreach_followup_v1",
    "personalization_score": "personalization_score_v1",
    "reply_draft": "reply_draft_v1",
}


class PromptNotFoundError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class PromptTemplate:
    version: str
    text: str

    def render(self, **values: str) -> str:
        out = self.text
        for key, value in values.items():
            out = out.replace(f"{{{{{key}}}}}", value)
        return out


@lru_cache(maxsize=32)
def load(version: str) -> PromptTemplate:
    path = _PROMPT_DIR / f"{version}.md"
    if not path.is_file():
        raise PromptNotFoundError(f"no prompt template '{version}' at {path}")
    return PromptTemplate(version=version, text=path.read_text(encoding="utf-8"))


def resolve_version(purpose: str, overrides: Mapping[str, object] | None = None) -> str:
    """Active version for ``purpose`` - a settings override wins over the default."""
    override = (overrides or {}).get(purpose)
    if isinstance(override, str) and override.strip():
        return override.strip()
    if purpose not in ACTIVE_PROMPTS:
        raise PromptNotFoundError(f"unknown prompt purpose '{purpose}'")
    return ACTIVE_PROMPTS[purpose]


def get(purpose: str, overrides: Mapping[str, object] | None = None) -> PromptTemplate:
    return load(resolve_version(purpose, overrides))
