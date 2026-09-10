"""Idempotency-Key replay cache (M11, ADR-033).

Applied to the ``POST /pipeline/stages/*:run`` endpoints (and any other mutating
route that opts in). The flow:

1. Handler calls :meth:`IdempotencyService.lookup` with the client's
   ``Idempotency-Key``. A hit returns the stored ``(status_code, body)`` - the
   handler short-circuits and never triggers the work again.
2. On a miss the handler does its work, then calls :meth:`store` in the **same
   transaction** that created the ``pipeline_runs`` row, so the key and the side
   effect commit atomically.

Keys older than ``retention.idempotency_key_hours`` are swept by the retention
job. A key is scoped to ``(key, method, path)`` so the same value on a different
route is independent.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.domains.ops.models import IdempotencyKey

_MAX_KEY_LEN = 200


@dataclass(slots=True)
class CachedResponse:
    status_code: int
    body: dict[str, Any]


class IdempotencyService:
    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def _hash(key: str, method: str, path: str) -> str:
        return hashlib.sha256(f"{key}\n{method}\n{path}".encode()).hexdigest()

    def lookup(self, key: str | None, method: str, path: str) -> CachedResponse | None:
        if not key:
            return None
        row = self._session.get(IdempotencyKey, self._hash(key.strip(), method, path))
        if row is None:
            return None
        return CachedResponse(status_code=row.status_code, body=row.response_body)

    def store(
        self, key: str | None, method: str, path: str, *, status_code: int, body: dict[str, Any]
    ) -> None:
        if not key:
            return
        key = key.strip()[:_MAX_KEY_LEN]
        row = IdempotencyKey(
            id=self._hash(key, method, path),
            request_key=key,
            method=method,
            path=path,
            status_code=status_code,
            response_body=body,
        )
        self._session.add(row)
        self._session.flush()
