"""Unit tests for the LLM router: routing, retry, fallback, cost, offline."""

from __future__ import annotations

import pytest

from app.integrations.llm.base import LLMError, LLMResponseError, LLMTransientError
from app.integrations.llm.router import LLMRouter, Route
from tests.fakes.llm import ScriptedProvider, ok_result

ROUTING = {"research": "openai:gpt-4o", "why_company": "openrouter:openai/gpt-4o-mini"}
FALLBACK = {"research": "openrouter:openai/gpt-4o"}


@pytest.fixture(autouse=True)
def _no_backoff_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _instant(_seconds: float) -> None:
        return None

    monkeypatch.setattr("app.integrations.llm.router.asyncio.sleep", _instant)


def _router(providers, *, retries: int = 2) -> LLMRouter:
    return LLMRouter(
        routing=ROUTING, fallback=FALLBACK, providers=providers, offline=False, retries=retries
    )


def test_route_parsing() -> None:
    r = Route("openrouter:openai/gpt-4o")
    assert (r.provider_key, r.model) == ("openrouter", "openai/gpt-4o")


async def test_primary_route_success_and_cost_filled() -> None:
    openai = ScriptedProvider("openai", [ok_result(content='{"ok": 1}')])
    router = _router({"openai": openai})
    result = await router.complete_for("research", "purpose: research\nprompt")
    assert result.content == '{"ok": 1}'
    assert result.usage.cost_usd > 0  # priced from the table
    assert openai.calls == 1


async def test_transient_error_retries_then_succeeds() -> None:
    openai = ScriptedProvider(
        "openai", [LLMTransientError("429"), LLMTransientError("429"), ok_result()]
    )
    router = _router({"openai": openai})
    await router.complete_for("research", "purpose: research")
    assert openai.calls == 3


async def test_falls_over_to_secondary_provider() -> None:
    openai = ScriptedProvider("openai", [LLMTransientError("boom")])
    openrouter = ScriptedProvider("openrouter", [ok_result(model="or")])
    router = _router({"openai": openai, "openrouter": openrouter})
    result = await router.complete_for("research", "purpose: research")
    assert result.model == "or"
    assert openrouter.calls == 1


async def test_bad_response_does_not_retry_same_route() -> None:
    openai = ScriptedProvider("openai", [LLMResponseError("garbage")])
    openrouter = ScriptedProvider("openrouter", [ok_result()])
    router = _router({"openai": openai, "openrouter": openrouter})
    await router.complete_for("research", "purpose: research")
    assert openai.calls == 1  # broke out immediately


async def test_all_routes_fail_raises_llm_error() -> None:
    openai = ScriptedProvider("openai", [LLMTransientError("x")])
    openrouter = ScriptedProvider("openrouter", [LLMTransientError("x")])
    router = _router({"openai": openai, "openrouter": openrouter}, retries=0)
    with pytest.raises(LLMError):
        await router.complete_for("research", "purpose: research")


async def test_offline_uses_echo_regardless_of_routing() -> None:
    router = LLMRouter(routing=ROUTING, offline=True)
    result = await router.complete_for("research", "purpose: research\ncompany: Acme")
    assert result.model.startswith("echo:")
    assert '"overview"' in result.content
