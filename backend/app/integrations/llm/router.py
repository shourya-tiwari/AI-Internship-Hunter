"""Task-based model routing with fallback (ADR-010 / ADR-025).

``settings["ai.model_routing"]`` maps a *purpose* (``research``, ``why_company``,
...) to ``"<provider>:<model>"``. ``settings["ai.model_fallback"]`` optionally maps
the same purposes to a second route tried when the first errors. Transient errors
are retried with exponential backoff before failing over.

The router itself is pure (no DB) - the metering / caching wrapper lives in
``domains/ai``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from functools import partial
from typing import Any, Protocol

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.resilience import CircuitBreaker, CircuitOpenError
from app.integrations.llm.base import (
    LLMError,
    LLMResponseError,
    LLMResult,
    LLMTransientError,
)
from app.integrations.llm.echo_provider import EchoLLMProvider
from app.integrations.llm.openai_provider import OpenAIProvider
from app.integrations.llm.openrouter import OpenRouterProvider
from app.integrations.llm.pricing import apply_cost

logger = get_logger(__name__)

_DEFAULT_RETRIES = 2


class _Provider(Protocol):
    name: str

    async def complete(
        self,
        *,
        prompt: str,
        model: str,
        temperature: float = ...,
        max_tokens: int | None = ...,
        response_schema: dict[str, Any] | None = ...,
    ) -> LLMResult: ...


class Route:
    __slots__ = ("model", "provider_key")

    def __init__(self, spec: str) -> None:
        provider_key, _, model = spec.partition(":")
        self.provider_key = provider_key.strip() or "openai"
        self.model = model.strip() or provider_key.strip()

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"Route({self.provider_key}:{self.model})"


class LLMRouter:
    def __init__(
        self,
        *,
        routing: Mapping[str, str],
        fallback: Mapping[str, str] | None = None,
        prices: Mapping[str, object] | None = None,
        retries: int = _DEFAULT_RETRIES,
        settings: Settings | None = None,
        providers: Mapping[str, _Provider] | None = None,
        offline: bool | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._routing = dict(routing)
        self._fallback = dict(fallback or {})
        self._prices = dict(prices or {})
        self._retries = max(0, retries)
        self._offline = self._settings.llm_offline if offline is None else offline
        self._explicit = dict(providers or {})
        self._cache: dict[str, _Provider] = {}

    def _provider(self, key: str) -> _Provider:
        if key in self._explicit:
            return self._explicit[key]
        if key not in self._cache:
            if key == "openrouter":
                self._cache[key] = OpenRouterProvider(self._settings)
            elif key == "echo":
                self._cache[key] = EchoLLMProvider()
            else:
                self._cache[key] = OpenAIProvider(self._settings)
        return self._cache[key]

    def _routes(self, purpose: str) -> list[Route]:
        primary = self._routing.get(purpose) or self._routing.get("research") or "openai:gpt-4o"
        routes = [Route(primary)]
        fb = self._fallback.get(purpose)
        if fb and Route(fb).provider_key != routes[0].provider_key:
            routes.append(Route(fb))
        if self._offline:
            return [Route(f"echo:{routes[0].model}")]
        return routes

    async def complete_for(
        self,
        purpose: str,
        prompt: str,
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResult:
        routes = self._routes(purpose)
        last_error: Exception | None = None

        for route in routes:
            provider = self._provider(route.provider_key)
            breaker = CircuitBreaker(f"llm:{route.provider_key}", fail_max=6, reset_after=60.0)
            call = partial(
                provider.complete,
                prompt=prompt,
                model=route.model,
                temperature=temperature,
                max_tokens=max_tokens,
                response_schema=response_schema,
            )
            for attempt in range(self._retries + 1):
                try:
                    result = await breaker.call(call, count_as_failure=LLMTransientError)
                except CircuitOpenError as exc:
                    last_error = exc
                    logger.warning(
                        "llm_route_circuit_open", purpose=purpose, provider=route.provider_key
                    )
                    break
                except LLMTransientError as exc:
                    last_error = exc
                    if attempt < self._retries:
                        await asyncio.sleep(min(2.0**attempt, 8.0))
                        continue
                    logger.warning(
                        "llm_route_exhausted", purpose=purpose, provider=route.provider_key
                    )
                    break
                except LLMResponseError as exc:
                    last_error = exc
                    logger.warning(
                        "llm_route_bad_response", purpose=purpose, provider=route.provider_key
                    )
                    break
                else:
                    result.usage = apply_cost(result.usage, route.model, overrides=self._prices)
                    return result

        raise LLMError(f"all LLM routes failed for '{purpose}': {last_error}")


def build_router(
    settings_map: Mapping[str, Any],
    *,
    settings: Settings | None = None,
    providers: Mapping[str, _Provider] | None = None,
) -> LLMRouter:
    """Construct a router from the effective settings map."""
    return LLMRouter(
        routing=settings_map.get("ai.model_routing", {}),
        fallback=settings_map.get("ai.model_fallback", {}),
        prices=settings_map.get("ai.model_prices", {}),
        retries=int(settings_map.get("ai.max_retries", _DEFAULT_RETRIES)),
        settings=settings,
        providers=providers,
    )
