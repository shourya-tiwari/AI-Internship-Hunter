"""Pagination, sorting, and list-response helpers (API_SPEC.md section 1)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from fastapi import Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import BadRequestError
from app.core.responses import ListEnvelope, PageMeta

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
        sort: str | None = Query(
            None, description="Field name; prefix with '-' for descending (e.g. '-created_at')"
        ),
    ) -> PageParams:
        return cls(page=page, page_size=page_size, sort=sort)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def apply_sort[R: tuple[Any, ...]](
    stmt: Select[R], sort: str | None, sortable: Mapping[str, Any]
) -> Select[R]:
    """Order ``stmt`` by ``sort`` (``"name"`` / ``"-created_at"``).

    ``sortable`` maps public field names to ORM columns; anything else is a 400.
    """
    if not sort:
        return stmt
    descending = sort.startswith("-")
    field = sort[1:] if descending else sort
    column = sortable.get(field)
    if column is None:
        raise BadRequestError(f"cannot sort by '{field}'; allowed: {', '.join(sorted(sortable))}")
    return stmt.order_by(column.desc() if descending else column.asc())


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


def list_envelope[Item](items: list[Item], meta: PageMeta) -> ListEnvelope[Item]:
    return ListEnvelope(data=items, meta=meta)
