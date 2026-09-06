"""Pagination helpers for list endpoints.

M0 has no list endpoints yet; this establishes the shape used from M1 onward
(API_SPEC.md section 1).
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.responses import PageMeta

MAX_PAGE_SIZE = 100


@dataclass(slots=True)
class PageParams:
    page: int
    page_size: int
    sort: str | None

    @classmethod
    def as_dependency(
        cls,
        page: int = Query(1, ge=1),
        page_size: int = Query(25, ge=1, le=MAX_PAGE_SIZE),
        sort: str | None = Query(None, description="Field name, prefix with '-' for descending"),
    ) -> PageParams:
        return cls(page=page, page_size=page_size, sort=sort)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def paginate[T](
    session: Session, stmt: Select[tuple[T]], params: PageParams
) -> tuple[list[T], PageMeta]:
    total = session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = list(session.scalars(stmt.limit(params.page_size).offset(params.offset)).all())
    total_pages = (total + params.page_size - 1) // params.page_size if params.page_size else 0
    return rows, PageMeta(
        page=params.page,
        page_size=params.page_size,
        total=total,
        total_pages=total_pages,
    )
