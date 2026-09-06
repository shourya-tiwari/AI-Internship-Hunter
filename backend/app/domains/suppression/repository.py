"""Persistence for the suppression list."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.domains.suppression.models import SuppressionEntry, SuppressionKind, SuppressionReason


class SuppressionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, value: str, kind: SuppressionKind, reason: SuppressionReason) -> None:
        stmt = (
            insert(SuppressionEntry)
            .values(value=value.strip().lower(), kind=kind.value, reason=reason.value)
            .on_conflict_do_nothing(index_elements=[SuppressionEntry.value])
        )
        self._session.execute(stmt)

    def contains(self, value: str) -> bool:
        return (
            self._session.scalar(
                select(SuppressionEntry.id).where(SuppressionEntry.value == value.strip().lower())
            )
            is not None
        )
