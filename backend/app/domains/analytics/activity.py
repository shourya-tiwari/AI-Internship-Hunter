"""Activity-log consumer + searchable timeline query (M10, ADR-032)."""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.events import DomainEvent
from app.core.logging import get_logger
from app.domains.analytics.models import ActivityEntry

logger = get_logger(__name__)


def record_activity(event: DomainEvent, session: Session) -> None:
    """Event-bus handler: one ``activity_log`` row per domain event."""
    title = event.title or event.name.replace("_", " ").title()
    summary = event.summary or ""
    session.add(
        ActivityEntry(
            type=event.name,
            title=title,
            summary=summary,
            search=f"{title} {summary}".lower()[:2000],
            entity_type=event.entity_type,
            entity_id=event.entity_id,
            payload=event.payload,
            occurred_at=event.occurred_at,
        )
    )


def _encode_cursor(occurred_at: datetime, row_id: uuid.UUID) -> str:
    raw = json.dumps([occurred_at.isoformat(), str(row_id)]).encode()
    return base64.urlsafe_b64encode(raw).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID] | None:
    try:
        ts, rid = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return datetime.fromisoformat(ts), uuid.UUID(rid)
    except (binascii.Error, ValueError, TypeError):
        return None


def query_timeline(
    session: Session,
    *,
    q: str | None = None,
    types: list[str] | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    stmt = select(ActivityEntry).order_by(ActivityEntry.occurred_at.desc(), ActivityEntry.id.desc())
    if q:
        stmt = stmt.where(ActivityEntry.search.ilike(f"%{q.strip().lower()}%"))
    if types:
        stmt = stmt.where(ActivityEntry.type.in_(types))
    if cursor and (decoded := _decode_cursor(cursor)):
        ts, rid = decoded
        stmt = stmt.where(
            (ActivityEntry.occurred_at < ts)
            | ((ActivityEntry.occurred_at == ts) & (ActivityEntry.id < rid))
        )
    rows = list(session.scalars(stmt.limit(limit + 1)).all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = _encode_cursor(rows[-1].occurred_at, rows[-1].id) if has_more and rows else None
    return {
        "data": [
            {
                "id": str(r.id),
                "type": r.type,
                "title": r.title,
                "summary": r.summary,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "occurred_at": r.occurred_at.isoformat(),
            }
            for r in rows
        ],
        "next_cursor": next_cursor,
    }
