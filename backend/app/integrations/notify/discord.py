"""Discord webhook notification channel (ADR-031)."""

from __future__ import annotations

import httpx

from app.core.config import get_settings
from app.integrations.notify.base import (
    NotifyConfigError,
    NotifyPermanentError,
    NotifyTransientError,
    OutgoingNotification,
)


class DiscordProvider:
    channel = "discord"

    def __init__(self) -> None:
        self._s = get_settings()

    def is_configured(self) -> bool:
        return bool(self._s.discord_webhook_url)

    async def send(self, message: OutgoingNotification) -> None:
        if not self.is_configured():
            raise NotifyConfigError("DISCORD_WEBHOOK_URL not configured")
        content = f"**{message.title}**\n{message.body}"
        if message.url:
            content += f"\n<{message.url}>"
        try:
            async with httpx.AsyncClient(timeout=self._s.notify_http_timeout) as client:
                resp = await client.post(
                    str(self._s.discord_webhook_url), json={"content": content[:1900]}
                )
        except httpx.HTTPError as exc:
            raise NotifyTransientError(f"discord unreachable: {exc}") from exc
        if resp.status_code == 429 or resp.status_code >= 500:
            raise NotifyTransientError(f"discord {resp.status_code}: {resp.text[:200]}")
        if resp.status_code not in (200, 204):
            raise NotifyPermanentError(f"discord {resp.status_code}: {resp.text[:200]}")
