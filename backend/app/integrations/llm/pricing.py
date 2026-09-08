"""Model price table and cost arithmetic (ADR-010).

Prices are US dollars per 1,000,000 tokens, ``(input, output)``. The built-in
table is a sane default; the operator can override or extend it at runtime via
``settings["ai.model_prices"]`` (same shape: ``{"<model>": [in, out]}``) without a
deploy. Unknown models fall back to :data:`_FALLBACK_PRICE` so a bill is never
silently zero.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.integrations.llm.base import LLMUsage

#: USD per 1M tokens, ``(input, output)``.
DEFAULT_MODEL_PRICES: dict[str, tuple[float, float]] = {
    # OpenAI
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-2024-11-20": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "o4-mini": (1.10, 4.40),
    # OpenRouter (common routes; approximate, override in settings if it matters)
    "openai/gpt-4o": (2.50, 10.00),
    "openai/gpt-4o-mini": (0.15, 0.60),
    "anthropic/claude-3.5-sonnet": (3.00, 15.00),
    "anthropic/claude-3.5-haiku": (0.80, 4.00),
    "google/gemini-2.0-flash-001": (0.10, 0.40),
    "meta-llama/llama-3.3-70b-instruct": (0.12, 0.30),
}

_FALLBACK_PRICE: tuple[float, float] = (5.00, 15.00)


def _table(overrides: Mapping[str, object] | None) -> dict[str, tuple[float, float]]:
    table = dict(DEFAULT_MODEL_PRICES)
    for model, price in (overrides or {}).items():
        if isinstance(price, (list, tuple)) and len(price) == 2:
            try:
                table[model] = (float(price[0]), float(price[1]))
            except (TypeError, ValueError):
                continue
    return table


def price_for(model: str, *, overrides: Mapping[str, object] | None = None) -> tuple[float, float]:
    """Return ``(input_per_1m, output_per_1m)`` for ``model``."""
    return _table(overrides).get(model, _FALLBACK_PRICE)


def estimate_cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    *,
    overrides: Mapping[str, object] | None = None,
) -> float:
    """Dollar cost of a call, rounded to 6 dp."""
    in_price, out_price = price_for(model, overrides=overrides)
    cost = (input_tokens / 1_000_000) * in_price + (output_tokens / 1_000_000) * out_price
    return round(cost, 6)


def apply_cost(
    usage: LLMUsage, model: str, *, overrides: Mapping[str, object] | None = None
) -> LLMUsage:
    """Return a copy of ``usage`` with ``cost_usd`` filled from the price table."""
    return usage.model_copy(
        update={
            "cost_usd": estimate_cost_usd(
                model, usage.input_tokens, usage.output_tokens, overrides=overrides
            )
        }
    )
