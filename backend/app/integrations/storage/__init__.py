"""Resume blob storage (ADR-006 / ADR-027)."""

from __future__ import annotations

from app.integrations.storage.base import (
    LocalResumeStorage,
    ResumeStorage,
    build_storage,
)

__all__ = ["LocalResumeStorage", "ResumeStorage", "build_storage"]
