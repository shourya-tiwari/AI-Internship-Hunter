"""Persistence for the LLM cost ledger / response cache (`llm_calls`)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import Subquery, func, select
from sqlalchemy.orm import Session

from app.domains.ai.models import LlmCall


@dataclass(slots=True)
class SpendRow:
    key: str
    cost_usd: float
    calls: int


@dataclass(slots=True)
class SpendReport:
    total_usd: float = 0.0
    calls: int = 0
    by_purpose: list[SpendRow] = field(default_factory=list)
    by_day: list[SpendRow] = field(default_factory=list)


class LlmCallRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def by_cache_key(self, cache_key: str) -> LlmCall | None:
        return self._session.scalar(select(LlmCall).where(LlmCall.cache_key == cache_key))

    def add(self, call: LlmCall) -> LlmCall:
        self._session.add(call)
        self._session.flush()
        return call

    def _billable(self, since: datetime | None) -> Subquery:
        stmt = select(LlmCall.purpose, LlmCall.cost_usd, LlmCall.created_at).where(
            LlmCall.status != "failed"
        )
        if since is not None:
            stmt = stmt.where(LlmCall.created_at >= since)
        return stmt.subquery()

    def spend_since(self, since: datetime | None) -> float:
        sq = self._billable(since)
        total = self._session.scalar(select(func.coalesce(func.sum(sq.c.cost_usd), 0)))
        return float(total or 0.0)

    def report_since(self, since: datetime | None) -> SpendReport:
        sq = self._billable(since)
        report = SpendReport()

        for purpose, cost, calls in self._session.execute(
            select(sq.c.purpose, func.coalesce(func.sum(sq.c.cost_usd), 0), func.count()).group_by(
                sq.c.purpose
            )
        ).all():
            report.by_purpose.append(SpendRow(key=purpose, cost_usd=float(cost), calls=int(calls)))
            report.total_usd += float(cost)
            report.calls += int(calls)
        report.by_purpose.sort(key=lambda r: r.cost_usd, reverse=True)

        day = func.date_trunc("day", sq.c.created_at)
        for d, cost, calls in self._session.execute(
            select(day, func.coalesce(func.sum(sq.c.cost_usd), 0), func.count())
            .group_by(day)
            .order_by(day)
        ).all():
            label = d.date().isoformat() if isinstance(d, datetime) else str(d)
            report.by_day.append(SpendRow(key=label, cost_usd=float(cost), calls=int(calls)))

        return report

    def count_for_company(self, company_id: uuid.UUID) -> int:
        return int(
            self._session.scalar(
                select(func.count()).select_from(LlmCall).where(LlmCall.company_id == company_id)
            )
            or 0
        )
