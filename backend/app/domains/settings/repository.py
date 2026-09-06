"""Persistence for the settings domain. No business rules here."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.domains.settings.models import Setting


class SettingsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def all_as_dict(self) -> dict[str, Any]:
        rows = self._session.scalars(select(Setting)).all()
        return {row.key: row.value for row in rows}

    def upsert(self, key: str, value: Any, updated_by: str) -> None:
        stmt = insert(Setting).values(key=key, value=value, updated_by=updated_by)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Setting.key],
            set_={"value": stmt.excluded.value, "updated_by": stmt.excluded.updated_by},
        )
        self._session.execute(stmt)
