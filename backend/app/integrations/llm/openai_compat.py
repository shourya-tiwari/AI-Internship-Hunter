"""Shared adapter for OpenAI-compatible ``/chat/completions`` HTTP APIs.

Both OpenAI and OpenRouter (ADR-025) speak the same wire format, so a single
`httpx`-based client backs both - no vendor SDK, which keeps dependencies thin and
CI hermetic. Retries are the router's job; this layer just classifies failures.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.core.logging import get_logger
from app.integrations.llm.base import (
    LLMResponseError,
    LLMResult,
    LLMTransientError,
    LLMUsage,
)

logger = get_logger(__name__)

_TRANSIENT_STATUS = frozenset({408, 409, 425, 429, 500, 502, 503, 504})


class OpenAICompatProvider:
    """Minimal chat-completions client for an OpenAI-compatible endpoint."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str | None,
        timeout: float = 60.0,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.name = name
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        self._extra_headers = extra_headers or {}

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    async def complete(
        self,
        *,
        prompt: str,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResult:
        if not self._api_key:
            raise LLMTransientError(f"{self.name}: no API key configured")

        messages = [{"role": "user", "content": prompt}]
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if response_schema is not None:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            **self._extra_headers,
        }

        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    f"{self._base_url}/chat/completions", json=payload, headers=headers
                )
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            raise LLMTransientError(f"{self.name}: {exc}") from exc

        latency_ms = int((time.monotonic() - started) * 1000)

        if response.status_code in _TRANSIENT_STATUS:
            raise LLMTransientError(
                f"{self.name}: HTTP {response.status_code} - {response.text[:200]}"
            )
        if response.status_code >= 400:
            raise LLMResponseError(
                f"{self.name}: HTTP {response.status_code} - {response.text[:200]}"
            )

        return self._parse(response.json(), model=model, latency_ms=latency_ms)

    def _parse(self, body: dict[str, Any], *, model: str, latency_ms: int) -> LLMResult:
        try:
            choice = body["choices"][0]
            content = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMResponseError(f"{self.name}: malformed response envelope") from exc

        usage_raw = body.get("usage") or {}
        usage = LLMUsage(
            input_tokens=int(usage_raw.get("prompt_tokens", 0) or 0),
            output_tokens=int(usage_raw.get("completion_tokens", 0) or 0),
        )
        return LLMResult(
            content=content,
            model=body.get("model", model),
            usage=usage,
            finish_reason=choice.get("finish_reason"),
            latency_ms=latency_ms,
            raw=body,
        )
