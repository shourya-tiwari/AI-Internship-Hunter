"""AI ledger use-cases: response cache lookup, call recording, budget, spend report.

This service is the single writer of ``llm_calls``. The research pipeline calls
:meth:`lookup_cache` before every model call and :meth:`record` after, and
:meth:`check_budget` before spending. ``GET /analytics/ai-spend`` is served by
:meth:`spend_report`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domains.ai.models import LlmCall, LlmCallStatus
from app.domains.ai.repository import LlmCallRepository
from app.domains.settings.service import SettingsService


class AiBudgetExceeded(RuntimeError):
    """The month-to-date AI spend has reached the configured budget."""

    def __init__(self, spent_usd: float, budget_usd: float) -> None:
        self.spent_usd = spent_usd
        self.budget_usd = budget_usd
        super().__init__(f"AI budget exceeded: ${spent_usd:.4f} of ${budget_usd:.2f}")


@dataclass(slots=True)
class BudgetStatus:
    month: str
    budget_usd: float
    spent_usd: float
    remaining_usd: float
    exceeded: bool


@dataclass(slots=True)
class RecordedUsage:
    input_tokens: int
    output_tokens: int
    cost_usd: float


def _month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


class AiLedgerService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = LlmCallRepository(session)
        self._settings = SettingsService(session)

    # -- cache ------------------------------------------------------------------
    def lookup_cache(self, cache_key: str) -> LlmCall | None:
        call = self._repo.by_cache_key(cache_key)
        if call is None or call.status == LlmCallStatus.FAILED:
            return None
        return call

    def record(
        self,
        *,
        purpose: str,
        model: str,
        prompt_version: str,
        cache_key: str,
        usage: RecordedUsage,
        response: dict[str, object] | None,
        status: LlmCallStatus,
        latency_ms: int | None = None,
        company_id: uuid.UUID | None = None,
    ) -> LlmCall:
        call = LlmCall(
            purpose=purpose,
            model=model,
            prompt_version=prompt_version,
            cache_key=cache_key,
            company_id=company_id,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=usage.cost_usd,
            latency_ms=latency_ms,
            status=status.value,
            response=response,
        )
        try:
            return self._repo.add(call)
        except IntegrityError:
            # Concurrent write on the same cache_key - reuse the winner.
            self._session.rollback()
            existing = self._repo.by_cache_key(cache_key)
            if existing is not None:
                return existing
            raise

    # -- budget ---------------------------------------------------------------
    def _budget_usd(self) -> float:
        return float(self._settings.get_value("ai.monthly_budget_usd") or 0.0)

    def month_to_date_spend(self) -> float:
        return round(self._repo.spend_since(_month_start()), 6)

    def budget_status(self) -> BudgetStatus:
        budget = self._budget_usd()
        spent = self.month_to_date_spend()
        return BudgetStatus(
            month=_month_start().strftime("%Y-%m"),
            budget_usd=budget,
            spent_usd=spent,
            remaining_usd=round(budget - spent, 6),
            exceeded=budget > 0 and spent >= budget,
        )

    def check_budget(self) -> None:
        status = self.budget_status()
        if status.exceeded:
            raise AiBudgetExceeded(status.spent_usd, status.budget_usd)

    # -- reporting ----------------------------------------------------------------
    def spend_report(self) -> dict[str, object]:
        status = self.budget_status()
        report = self._repo.report_since(_month_start())
        return {
            "month": status.month,
            "budget_usd": status.budget_usd,
            "spent_usd": status.spent_usd,
            "remaining_usd": status.remaining_usd,
            "exceeded": status.exceeded,
            "calls": report.calls,
            "by_purpose": [
                {"purpose": r.key, "cost_usd": round(r.cost_usd, 6), "calls": r.calls}
                for r in report.by_purpose
            ],
            "by_day": [
                {"date": r.key, "cost_usd": round(r.cost_usd, 6), "calls": r.calls}
                for r in report.by_day
            ],
        }
