"""The reply-scan stage (M8, ADR-030).

Polls Gmail for new inbound messages, resuming from
``gmail_sync_state.history_id`` (falls back to a `messages.list` query the first
time), and hands each one to ``ThreadService.ingest_inbound`` (idempotent on
``gmail_message_id``). Async I/O (Gmail) then a sync persist section, matching the
other pipelines (ADR-023).
"""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.errors import DependencyUnavailableError
from app.core.logging import get_logger
from app.domains.email.models import GmailSyncState
from app.domains.email.oauth_service import OAuthTokenService
from app.domains.settings.service import SettingsService
from app.domains.threads.service import ThreadService
from app.integrations.gmail.base import GmailClient, GmailError, InboundMessage, build_gmail_client
from app.pipelines.base import RunTracker
from app.pipelines.models import PipelineRun

logger = get_logger(__name__)

REPLY_SCAN_KIND = "reply_scan"
_MAX_MESSAGES = 100


def _sync_state(session: Session) -> GmailSyncState:
    state = session.get(GmailSyncState, True)
    if state is None:
        state = GmailSyncState(id=True)
        session.add(state)
        session.flush()
    return state


async def run_reply_scan(
    session: Session,
    run: PipelineRun,
    *,
    gmail: GmailClient | None = None,
    oauth: OAuthTokenService | None = None,
) -> dict[str, object]:
    tracker = RunTracker(session, run)
    gmail = gmail or build_gmail_client()
    oauth = oauth or OAuthTokenService(session, client=gmail)
    settings_map = SettingsService(session).get_effective_map()
    poll_query = str(settings_map.get("replies.poll_query", "in:inbox newer_than:2d"))

    try:
        access_token, _ = await oauth.get_valid_access_token()
    except DependencyUnavailableError as exc:
        tracker.finalize({"skipped": str(exc)})
        return {"skipped": str(exc)}

    state = _sync_state(session)
    totals: Counter[str] = Counter()

    try:
        if state.history_id:
            page = await gmail.list_history(access_token, state.history_id)
            message_ids = page.message_ids
            new_history_id = page.new_history_id
        else:
            message_ids = await gmail.list_message_ids(
                access_token, poll_query, max_results=_MAX_MESSAGES
            )
            profile = await gmail.get_profile(access_token)
            new_history_id = profile.get("historyId")
    except GmailError as exc:
        tracker.fail(f"gmail: {exc}")
        raise

    messages: list[InboundMessage] = []
    for mid in message_ids[:_MAX_MESSAGES]:
        try:
            messages.append(await gmail.get_message(access_token, mid))
        except GmailError as exc:
            logger.warning("reply_scan_fetch_failed", message_id=mid, error=str(exc))
            totals["fetch_failed"] += 1

    # -- persist (sync) --------------------------------------------------------
    service = ThreadService(session)
    for msg in messages:
        tracker.ensure_not_cancelled()
        result = service.ingest_inbound(msg)
        if result.skipped == "already_ingested":
            totals["already_seen"] += 1
        elif result.skipped:
            totals["skipped"] += 1
        elif result.bounced:
            totals["bounces"] += 1
        elif result.is_auto_reply:
            totals["auto_replies"] += 1
        elif result.genuine_reply:
            totals["genuine_replies"] += 1
            totals["queue_rows_paused"] += result.queue_paused
            if result.draft_worthy:
                totals["draft_worthy"] += 1
        else:
            totals["other"] += 1

    if new_history_id:
        state.history_id = str(new_history_id)
    state.last_full_sync_at = datetime.now(UTC)
    session.flush()

    stats: dict[str, object] = {
        "messages_scanned": len(messages),
        "genuine_replies": totals["genuine_replies"],
        "auto_replies": totals["auto_replies"],
        "bounces": totals["bounces"],
        "already_seen": totals["already_seen"],
        "queue_rows_paused": totals["queue_rows_paused"],
        "draft_worthy": totals["draft_worthy"],
        "fetch_failed": totals["fetch_failed"],
    }
    next_stages = ["followups"] if totals["genuine_replies"] or totals["draft_worthy"] else []
    tracker.finalize(stats, next_stages=next_stages)
    return stats


def run_reply_scan_sync(session: Session, run: PipelineRun) -> dict[str, object]:
    return asyncio.run(run_reply_scan(session, run))
