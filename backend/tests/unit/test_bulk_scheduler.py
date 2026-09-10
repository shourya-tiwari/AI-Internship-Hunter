"""Unit tests for bulk scheduling + mode resolution (M7)."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta

from app.domains.email.policy import SendingSnapshot, plan_slots, resolve_mode

_S = {
    "sending.daily_cap": 20,
    "sending.hourly_cap": 5,
    "sending.window": {"start": "09:00", "end": "17:00", "timezone": "UTC"},
    "sending.min_gap_seconds": 600,
    "sending.max_gap_seconds": 1800,
    "sending.warmup": {"enabled": False},
    "sending.global_paused": False,
}


def _snap(**over: object) -> SendingSnapshot:
    return SendingSnapshot.from_settings({**_S, **over})


def _at(y: int = 2026, mo: int = 9, d: int = 10, h: int = 10) -> datetime:
    return datetime(y, mo, d, h, 0, tzinfo=UTC)


def test_slots_are_ordered_within_window_with_gaps() -> None:
    slots = plan_slots(5, snap=_snap(), now=_at(h=10), seed=1)
    assert len(slots) == 5
    assert slots == sorted(slots)
    for a, b in itertools.pairwise(slots):
        gap = (b - a).total_seconds()
        assert 600 <= gap <= 1800 or gap > 1800  # gap, or a window roll
    for s in slots:
        assert 9 <= s.astimezone(UTC).hour < 17


def test_slots_roll_to_next_day_past_the_daily_cap() -> None:
    slots = plan_slots(6, snap=_snap(**{"sending.daily_cap": 3}), now=_at(h=10), seed=2)
    days = {s.date() for s in slots}
    assert len(slots) == 6 and len(days) == 2


def test_slots_start_at_next_window_open_when_called_early() -> None:
    slots = plan_slots(2, snap=_snap(), now=_at(h=3), seed=3)
    assert slots[0].astimezone(UTC).hour == 9


def test_slots_account_for_already_sent_today() -> None:
    snap = _snap(**{"sending.daily_cap": 4})
    slots = plan_slots(4, snap=snap, now=_at(h=10), sent_today=3, seed=4)
    # only 1 slot fits today, the rest roll to tomorrow
    assert slots[0].date() == _at().date()
    assert slots[1].date() == (_at() + timedelta(days=1)).date()


def test_resolve_mode_overrides() -> None:
    s = {
        "sending.default_mode": "manual",
        "sending.mode_overrides": {
            "company:abc": "bulk",
            "priority:dream": "bulk",
        },
    }
    assert resolve_mode(s, company_id="abc", priority="normal") == "bulk"
    assert resolve_mode(s, company_id="xyz", priority="dream") == "bulk"
    assert resolve_mode(s, company_id="xyz", priority="normal") == "manual"
    assert resolve_mode({"sending.default_mode": "bulk"}, company_id=None, priority=None) == "bulk"
