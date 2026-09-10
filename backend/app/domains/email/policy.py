"""Sending policy - a pure decision function (no DB, no clock of its own).

Given the effective ``sending.*`` settings, the current sent-counts, and a
reference time, :func:`evaluate` answers "may the dispatcher send right now?" and,
if not, when to try again. Kept side-effect-free so the caps / window / warmup
logic is unit-tested in isolation (ADR-013 guardrails).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_DEFAULT_TZ = "UTC"


@dataclass(slots=True)
class SendDecision:
    may_send: bool
    reason: str = ""
    retry_at: datetime | None = None  # UTC; when the next attempt could succeed


@dataclass(slots=True)
class SendingSnapshot:
    daily_cap: int
    hourly_cap: int
    window_start: time
    window_end: time
    tz: ZoneInfo
    global_paused: bool
    warmup: dict[str, Any]
    min_gap_seconds: int = 900
    max_gap_seconds: int = 7200

    @classmethod
    def from_settings(cls, s: dict[str, Any], *, profile_tz: str | None = None) -> SendingSnapshot:
        window = s.get("sending.window", {}) or {}
        tz_name = profile_tz or window.get("timezone") or _DEFAULT_TZ
        try:
            tz = ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, ValueError):
            tz = ZoneInfo(_DEFAULT_TZ)
        lo = int(s.get("sending.min_gap_seconds", 900) or 0)
        hi = int(s.get("sending.max_gap_seconds", 7200) or 0)
        return cls(
            daily_cap=int(s.get("sending.daily_cap", 20) or 0),
            hourly_cap=int(s.get("sending.hourly_cap", 5) or 0),
            window_start=_parse_time(window.get("start", "09:00")),
            window_end=_parse_time(window.get("end", "18:00")),
            tz=tz,
            global_paused=bool(s.get("sending.global_paused", False)),
            warmup=dict(s.get("sending.warmup", {}) or {}),
            min_gap_seconds=lo,
            max_gap_seconds=max(hi, lo + 1),
        )


def _parse_time(value: str) -> time:
    try:
        hh, _, mm = str(value).partition(":")
        return time(int(hh), int(mm or 0))
    except (TypeError, ValueError):
        return time(9, 0)


def effective_daily_cap(
    snap: SendingSnapshot, *, first_send_at: datetime | None, now: datetime
) -> int:
    """Apply the warmup ramp: cap grows by ``step`` every ``every_days``."""
    if not snap.warmup.get("enabled") or first_send_at is None:
        return snap.daily_cap
    start_cap = int(snap.warmup.get("start_cap", 5))
    step = int(snap.warmup.get("step", 5))
    every = max(1, int(snap.warmup.get("every_days", 2)))
    days = max(0, (now - first_send_at).days)
    ramped = start_cap + step * (days // every)
    return min(snap.daily_cap, max(start_cap, ramped))


def _next_window_open(snap: SendingSnapshot, now: datetime) -> datetime:
    local = now.astimezone(snap.tz)
    today_open = local.replace(
        hour=snap.window_start.hour, minute=snap.window_start.minute, second=0, microsecond=0
    )
    today_close = local.replace(
        hour=snap.window_end.hour, minute=snap.window_end.minute, second=0, microsecond=0
    )
    if local < today_open:
        return today_open.astimezone(UTC)
    if local >= today_close:
        return (today_open + timedelta(days=1)).astimezone(UTC)
    return now  # already inside the window


def within_window(snap: SendingSnapshot, now: datetime) -> bool:
    local = now.astimezone(snap.tz).time()
    if snap.window_start <= snap.window_end:
        return snap.window_start <= local < snap.window_end
    return local >= snap.window_start or local < snap.window_end  # window spans midnight


def evaluate(
    snap: SendingSnapshot,
    *,
    sent_today: int,
    sent_this_hour: int,
    first_send_at: datetime | None,
    now: datetime | None = None,
    force: bool = False,
) -> SendDecision:
    now = now or datetime.now(UTC)

    if snap.global_paused:
        return SendDecision(False, "global_paused")  # even ``force`` respects the emergency stop

    if force:
        return SendDecision(True, "forced")

    cap = effective_daily_cap(snap, first_send_at=first_send_at, now=now)
    if cap and sent_today >= cap:
        midnight = now.astimezone(snap.tz).replace(
            hour=0, minute=0, second=0, microsecond=0
        ) + timedelta(days=1)
        return SendDecision(False, "daily_cap", midnight.astimezone(UTC))

    if snap.hourly_cap and sent_this_hour >= snap.hourly_cap:
        next_hour = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        return SendDecision(False, "hourly_cap", next_hour)

    if not within_window(snap, now):
        return SendDecision(False, "window", _next_window_open(snap, now))

    return SendDecision(True, "ok")


# --------------------------------------------------------------------------- #
# Bulk scheduling (M7) - spread N sends across upcoming windows                #
# --------------------------------------------------------------------------- #


def resolve_mode(
    settings_map: dict[str, Any], *, company_id: str | None, priority: str | None
) -> str:
    """Per-company / per-priority override wins over ``sending.default_mode``."""
    overrides = settings_map.get("sending.mode_overrides", {}) or {}
    if company_id and (m := overrides.get(f"company:{company_id}")):
        return str(m)
    if priority and (m := overrides.get(f"priority:{priority}")):
        return str(m)
    return str(settings_map.get("sending.default_mode", "manual"))


def _window_span(snap: SendingSnapshot, day_local: datetime) -> tuple[datetime, datetime]:
    open_ = day_local.replace(
        hour=snap.window_start.hour, minute=snap.window_start.minute, second=0, microsecond=0
    )
    close = day_local.replace(
        hour=snap.window_end.hour, minute=snap.window_end.minute, second=0, microsecond=0
    )
    if close <= open_:  # window spans midnight - clamp to end of day for scheduling
        close = day_local.replace(hour=23, minute=59, second=0, microsecond=0)
    return open_, close


def plan_slots(
    count: int,
    *,
    snap: SendingSnapshot,
    now: datetime,
    first_send_at: datetime | None = None,
    sent_today: int = 0,
    seed: int | None = None,
) -> list[datetime]:
    """Return ``count`` UTC send times spread across upcoming windows.

    Random gap ``[min_gap, max_gap]`` between consecutive sends; rolls to the next
    window when one closes; never more than the warmup-effective daily cap per
    local calendar day. Deterministic for a given ``seed``.
    """
    rng = random.Random(seed)  # noqa: S311 - scheduling jitter, not security
    slots: list[datetime] = []
    cursor_local = now.astimezone(snap.tz)
    day = cursor_local.replace(hour=0, minute=0, second=0, microsecond=0)
    placed_today = sent_today
    guard = 0
    while len(slots) < count and guard < count * 8 + 64:
        guard += 1
        open_, close = _window_span(snap, day)
        cap = effective_daily_cap(snap, first_send_at=first_send_at, now=day.astimezone(UTC))
        if cursor_local < open_:
            cursor_local = open_
        if cursor_local >= close or (cap and placed_today >= cap):
            day = day + timedelta(days=1)
            cursor_local = day
            placed_today = 0
            continue
        slots.append(cursor_local.astimezone(UTC))
        placed_today += 1
        gap = rng.randint(snap.min_gap_seconds, snap.max_gap_seconds)
        cursor_local = cursor_local + timedelta(seconds=gap)
    return slots
