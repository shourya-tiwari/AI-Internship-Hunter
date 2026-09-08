"""Unit tests for the LLM price table + cost arithmetic."""

from __future__ import annotations

from app.integrations.llm.base import LLMUsage
from app.integrations.llm.pricing import apply_cost, estimate_cost_usd, price_for


def test_known_model_price() -> None:
    assert price_for("gpt-4o") == (2.50, 10.00)


def test_unknown_model_uses_fallback_not_zero() -> None:
    in_p, out_p = price_for("some-new-model")
    assert in_p > 0 and out_p > 0


def test_settings_override_wins() -> None:
    assert price_for("gpt-4o", overrides={"gpt-4o": [1.0, 2.0]}) == (1.0, 2.0)


def test_malformed_override_ignored() -> None:
    assert price_for("gpt-4o", overrides={"gpt-4o": "cheap"}) == (2.50, 10.00)


def test_estimate_cost() -> None:
    # 1M input @ $2.50 + 1M output @ $10 = $12.50
    assert estimate_cost_usd("gpt-4o", 1_000_000, 1_000_000) == 12.5


def test_apply_cost_fills_usage() -> None:
    usage = apply_cost(LLMUsage(input_tokens=1_000_000, output_tokens=0), "gpt-4o-mini")
    assert usage.cost_usd == 0.15
