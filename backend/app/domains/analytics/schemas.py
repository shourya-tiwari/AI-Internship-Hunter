"""Response schemas for the analytics domain (API_SPEC.md section 4.9)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class ReportRead(BaseModel):
    model_config = {"from_attributes": True}

    id: str
    kind: str
    period_key: str
    stats: dict[str, Any]
    rendered_md: str
    created_at: datetime
    updated_at: datetime


class TimelineEntry(BaseModel):
    id: str
    type: str
    title: str
    summary: str
    entity_type: str | None
    entity_id: str | None
    occurred_at: str


class TimelinePage(BaseModel):
    data: list[TimelineEntry]
    next_cursor: str | None = None
