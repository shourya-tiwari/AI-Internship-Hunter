"""Provider-neutral LLM interface.

Domain and pipeline code depends only on :class:`LLMProvider`; adapters wrap the
vendor SDKs. See ARCHITECTURE.md section 6.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel


class LLMUsage(BaseModel):
    input_tokens: int
    output_tokens: int
    cost_usd: float


class LLMResult(BaseModel):
    """A single completion plus accounting metadata."""

    content: str
    model: str
    usage: LLMUsage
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
        """Return a completion for ``prompt`` using ``model``."""
        ...
