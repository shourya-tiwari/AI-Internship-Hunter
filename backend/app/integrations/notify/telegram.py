"""Telegram bot notification channel (ADR-031)."""

from __future__ import annotations

import httpx

from app.core.config import get_settings
from app.integrations.notify.base import (
    NotifyConfigError,
    NotifyPermanentError,
    NotifyTransientError,
    OutgoingNotification,
)


class TelegramProvider:
    channel = "telegram"

    def __init__(self) -> None:
        self._s = get_settings()

    def is_configured(self) -> bool:
        return bool(self._s.telegram_bot_token and self._s.telegram_chat_id)

    async def send(self, message: OutgoingNotification) -> None:
        if not self.is_configured():
            raise NotifyConfigError("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not configured")
        text = f"*{_esc(message.title)}*\n{_esc(message.body)}"
        if message.url:
            text += f"\n{message.url}"
        url = f"https://api.telegram.org/bot{self._s.telegram_bot_token}/sendMessage"
        try:
            async with httpx.AsyncClient(timeout=self._s.notify_http_timeout) as client:
                resp = await client.post(
                    url,
                    json={
                        "chat_id": self._s.telegram_chat_id,
                        "text": text,
                        "parse_mode": "Markdown",
                        "disable_web_page_preview": True,
                    },
                )
        except httpx.HTTPError as exc:
            raise NotifyTransientError(f"telegram unreachable: {exc}") from exc
        if resp.status_code == 429 or resp.status_code >= 500:
            raise NotifyTransientError(f"telegram {resp.status_code}: {resp.text[:200]}")
        if resp.status_code != 200:
            raise NotifyPermanentError(f"telegram {resp.status_code}: {resp.text[:200]}")


def _esc(text: str) -> str:
    for ch in ("_", "*", "`", "["):
        text = text.replace(ch, f"\\{ch}")
    return text
