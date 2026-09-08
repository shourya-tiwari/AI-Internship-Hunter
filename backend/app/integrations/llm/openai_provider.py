"""OpenAI adapter (``LLMProvider``)."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.integrations.llm.openai_compat import OpenAICompatProvider


class OpenAIProvider(OpenAICompatProvider):
    key = "openai"

    def __init__(self, settings: Settings | None = None) -> None:
        settings = settings or get_settings()
        super().__init__(
            name="openai",
            base_url=settings.openai_base_url,
            api_key=settings.openai_api_key,
            timeout=settings.ai_http_timeout,
        )
