"""Dashboard + analytics + reports + CSV export (API_SPEC.md section 4.9, M10)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import NotFoundError, UnprocessableError
from app.core.events import ALL_EVENTS
from app.core.responses import Envelope
from app.core.security import Principal, require_owner
from app.domains.analytics.activity import query_timeline
from app.domains.analytics.export import DATASETS, stream_csv
from app.domains.analytics.models import Report
from app.domains.analytics.schemas import ReportRead
from app.domains.analytics.service import AnalyticsService

router = APIRouter(tags=["analytics"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]


@router.get("/dashboard/summary", response_model=Envelope[dict[str, Any]])
def dashboard_summary(_: OwnerDep, session: DbDep) -> Envelope[dict[str, Any]]:
    return Envelope(data=AnalyticsService(session).dashboard())


@router.get("/analytics/funnel", response_model=Envelope[list[dict[str, Any]]])
def analytics_funnel(_: OwnerDep, session: DbDep) -> Envelope[list[dict[str, Any]]]:
    return Envelope(data=AnalyticsService(session).funnel())


@router.get("/analytics/activity", response_model=Envelope[dict[str, Any]])
def analytics_activity(
    _: OwnerDep,
    session: DbDep,
    granularity: str = Query("day", pattern="^(day|week|month)$"),
    buckets: int = Query(30, ge=1, le=120),
) -> Envelope[dict[str, Any]]:
    return Envelope(
        data=AnalyticsService(session).activity_series(granularity=granularity, buckets=buckets)
    )


@router.get("/analytics/timeline", response_model=Envelope[dict[str, Any]])
def analytics_timeline(
    _: OwnerDep,
    session: DbDep,
    q: str | None = Query(None),
    type: list[str] | None = Query(None),
    cursor: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
) -> Envelope[dict[str, Any]]:
    return Envelope(data=query_timeline(session, q=q, types=type, cursor=cursor, limit=limit))


@router.get("/analytics/discovery", response_model=Envelope[dict[str, Any]])
def analytics_discovery(_: OwnerDep, session: DbDep) -> Envelope[dict[str, Any]]:
    return Envelope(data=AnalyticsService(session).discovery_stats())


@router.get("/analytics/research", response_model=Envelope[dict[str, Any]])
def analytics_research(_: OwnerDep, session: DbDep) -> Envelope[dict[str, Any]]:
    return Envelope(data=AnalyticsService(session).research_stats())


@router.get("/analytics/queue", response_model=Envelope[dict[str, Any]])
def analytics_queue(_: OwnerDep, session: DbDep) -> Envelope[dict[str, Any]]:
    return Envelope(data=AnalyticsService(session).queue_stats())


@router.get("/analytics/gmail", response_model=Envelope[dict[str, Any]])
def analytics_gmail(_: OwnerDep, session: DbDep) -> Envelope[dict[str, Any]]:
    return Envelope(data=AnalyticsService(session).gmail_stats())


@router.get("/analytics/events", response_model=Envelope[list[str]])
def analytics_event_types(_: OwnerDep) -> Envelope[list[str]]:
    return Envelope(data=list(ALL_EVENTS))


@router.get("/reports/{kind}", response_model=Envelope[ReportRead])
def get_report(
    kind: str,
    _: OwnerDep,
    session: DbDep,
    date_: date | None = Query(None, alias="date"),
    week: str | None = Query(None),
    month: str | None = Query(None),
) -> Envelope[ReportRead]:
    if kind not in ("daily", "weekly", "monthly"):
        raise NotFoundError(f"no report kind {kind!r}")
    stmt = select(Report).where(Report.kind == kind)
    key = _resolve_period_key(kind, date_, week, month)
    if key:
        stmt = stmt.where(Report.period_key == key)
    row = session.scalars(stmt.order_by(Report.created_at.desc()).limit(1)).first()
    if row is None:
        raise NotFoundError(f"no {kind} report" + (f" for {key}" if key else ""))
    return Envelope(data=_to_read(row))


@router.get("/analytics/export")
def export_csv(_: OwnerDep, session: DbDep, dataset: str = Query(...)) -> StreamingResponse:
    if dataset not in DATASETS:
        raise UnprocessableError(
            detail=f"dataset must be one of {', '.join(DATASETS)}",
            errors=[{"field": "dataset", "code": "invalid", "message": "unknown dataset"}],
        )
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return StreamingResponse(
        stream_csv(session, dataset),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{dataset}_{stamp}.csv"'},
    )


def _resolve_period_key(
    kind: str, date_: date | None, week: str | None, month: str | None
) -> str | None:
    if kind == "daily" and date_:
        return date_.isoformat()
    if kind == "weekly" and week:
        return week
    if kind == "monthly" and month:
        return month
    return None


def _to_read(row: Report) -> ReportRead:
    return ReportRead(
        id=str(row.id),
        kind=row.kind,
        period_key=row.period_key,
        stats=row.stats,
        rendered_md=row.rendered_md,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
