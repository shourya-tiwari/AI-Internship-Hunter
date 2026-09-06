"""Profile use-cases."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.domains.profile.models import Profile
from app.domains.profile.repository import ProfileRepository
from app.domains.profile.schemas import ProfileResponse, ProfileUpdate

_URL_FIELDS = ("portfolio_url", "github_url", "linkedin_url")


def _is_complete(profile: Profile) -> bool:
    """The profile is usable for outreach once we know who to send as."""
    return bool(profile.full_name and profile.from_email)


def _to_response(profile: Profile) -> ProfileResponse:
    return ProfileResponse(
        full_name=profile.full_name,
        headline=profile.headline,
        summary=profile.summary,
        portfolio_url=profile.portfolio_url,
        github_url=profile.github_url,
        linkedin_url=profile.linkedin_url,
        skills=profile.skills,
        projects=profile.projects,
        target_roles=profile.target_roles,
        target_locations=profile.target_locations,
        exclusions=profile.exclusions,
        from_email=profile.from_email,
        sending_timezone=profile.sending_timezone,
        updated_at=profile.updated_at,
        profile_complete=_is_complete(profile),
    )


class ProfileService:
    def __init__(self, session: Session) -> None:
        self._repo = ProfileRepository(session)

    def get(self) -> ProfileResponse:
        return _to_response(self._repo.get_or_create())

    def replace(self, payload: ProfileUpdate) -> ProfileResponse:
        values: dict[str, Any] = payload.model_dump(mode="json")
        for field in _URL_FIELDS:
            if values.get(field) is not None:
                values[field] = str(values[field])
        return _to_response(self._repo.replace(values))

    def is_complete(self) -> bool:
        return _is_complete(self._repo.get_or_create())
