"""Import-all module so Alembic and tooling see every ORM model.

Import this (not the individual model modules) wherever the full metadata is needed.
"""

from __future__ import annotations

from app.core.db import Base
from app.domains.email.models import GmailSyncState, OAuthToken
from app.domains.profile.models import Profile
from app.domains.settings.models import Setting

__all__ = ["Base", "GmailSyncState", "OAuthToken", "Profile", "Setting"]
