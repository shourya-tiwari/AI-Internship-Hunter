"""Provider-neutral LLM interface.

Domain and pipeline code depends only on :class:`LLMProvider`; adapters wrap the
vendor HTTP APIs. See ARCHITECTURE.md section 6 and DECISIONS.md ADR-010 / ADR-025.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel


class LLMError(RuntimeError):
    """Base class for LLM adapter failures."""


class LLMTransientError(LLMError):
    """A retryable failure - network error, timeout, 429, or 5xx."""


class LLMResponseError(LLMError):
    """The provider answered but the payload was unusable (bad JSON, no choices)."""


class LLMUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class LLMResult(BaseModel):
    """A single completion plus accounting metadata."""

    content: str
    model: str
    usage: LLMUsage
    finish_reason: str | None = None
    latency_ms: int = 0
    raw: dict[str, Any] | None = None


@runtime_checkable
class LLMProvider(Protocol):
    """Minimal surface the rest of the system relies on."""

    name: str

    async def complete(
        self,
        *,
        prompt: str,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResult:
        """Return a completion for ``prompt`` using ``model``.

        ``response_schema`` - when given - asks the provider for JSON output
        (JSON mode / structured outputs). Adapters that cannot enforce it still
        pass the instruction through in the prompt.
        """
        ...
