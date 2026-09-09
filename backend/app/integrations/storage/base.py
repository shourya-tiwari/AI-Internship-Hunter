"""Resume blob storage port (ADR-006 / ADR-027).

Domain code stores an opaque object key on the ``resumes`` row; the bytes live
behind this interface - a local directory for self-hosted / dev, a Supabase Storage
bucket once provisioned. A fake in tests keeps CI off the filesystem.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol
from uuid import uuid4

from app.core.config import Settings, get_settings

__all__ = ["LocalResumeStorage", "ResumeStorage", "build_storage"]


class ResumeStorage(Protocol):
    def save(self, *, file_name: str, data: bytes, content_type: str | None) -> str: ...

    def read(self, path: str) -> bytes: ...

    def delete(self, path: str) -> None: ...


class LocalResumeStorage:
    """Writes files under a directory; the object key is a relative path."""

    def __init__(self, root: str) -> None:
        self._root = Path(root)

    def save(self, *, file_name: str, data: bytes, content_type: str | None) -> str:
        del content_type
        suffix = Path(file_name).suffix
        key = f"{uuid4().hex}{suffix}"
        self._root.mkdir(parents=True, exist_ok=True)
        (self._root / key).write_bytes(data)
        return key

    def read(self, path: str) -> bytes:
        return (self._root / path).read_bytes()

    def delete(self, path: str) -> None:
        target = self._root / path
        if target.is_file():
            target.unlink()


def build_storage(settings: Settings | None = None) -> ResumeStorage:
    settings = settings or get_settings()
    return LocalResumeStorage(settings.resume_storage_dir)
