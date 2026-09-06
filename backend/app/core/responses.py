"""Response envelopes.

Every endpoint returns ``{"data": ...}``; list endpoints add ``{"meta": ...}``.
See API_SPEC.md section 1.
"""

from __future__ import annotations

from pydantic import BaseModel


class Envelope[T](BaseModel):
    data: T


class PageMeta(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int


class ListEnvelope[T](BaseModel):
    data: list[T]
    meta: PageMeta
