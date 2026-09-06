"""Persistence for the profile singleton."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domains.profile.models import Profile


class ProfileRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self) -> Profile | None:
        return self._session.scalar(select(Profile).where(Profile.id.is_(True)))

    def get_or_create(self) -> Profile:
        profile = self.get()
        if profile is None:
            profile = Profile(id=True)
            self._session.add(profile)
            self._session.flush()
        return profile

    def replace(self, values: dict[str, Any]) -> Profile:
        profile = self.get_or_create()
        for field, value in values.items():
            setattr(profile, field, value)
        self._session.flush()
        return profile
