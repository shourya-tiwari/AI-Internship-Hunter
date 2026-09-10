"""Response schemas for the ops domain (API_SPEC.md section 4.14, M11)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class DeadLetterRead(BaseModel):
    id: str
    task_name: str
    task_id: str | None
    task_args: list[Any]
    task_kwargs: dict[str, Any]
    error: str
    retries: int
    status: str
    correlation_id: str | None
    created_at: datetime
    handled_at: datetime | None


class RequeueResult(BaseModel):
    requeued: str


class GdprExport(BaseModel):
    email: str
    generated_at: datetime
    contacts: list[dict[str, Any]]
    outreach_messages: list[dict[str, Any]]
    threads: list[dict[str, Any]]
    suppression: list[dict[str, Any]]
    company_ids: list[str]


class EraseResult(BaseModel):
    email: str
    contacts_deleted: int
    suppressed: bool
