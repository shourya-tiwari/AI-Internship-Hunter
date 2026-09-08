"""OpenRouter adapter (``LLMProvider``) - the OpenAI-compatible fallback route."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.integrations.llm.openai_compat import OpenAICompatProvider


class OpenRouterProvider(OpenAICompatProvider):
    key = "openrouter"

    def __init__(self, settings: Settings | None = None) -> None:
        settings = settings or get_settings()
        headers: dict[str, str] = {}
        if settings.openrouter_referer:
            headers["HTTP-Referer"] = settings.openrouter_referer
        if settings.openrouter_title:
            headers["X-Title"] = settings.openrouter_title
        super().__init__(
            name="openrouter",
            base_url=settings.openrouter_base_url,
            api_key=settings.openrouter_api_key,
            timeout=settings.ai_http_timeout,
            extra_headers=headers,
        )
