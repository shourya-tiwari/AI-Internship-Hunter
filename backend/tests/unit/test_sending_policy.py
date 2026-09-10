"""Unit tests for the pure sending-policy decision function (M6)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.domains.email.policy import SendingSnapshot, effective_daily_cap, evaluate

_BASE = {
    "sending.daily_cap": 20,
    "sending.hourly_cap": 5,
    "sending.window": {"start": "09:00", "end": "18:00", "timezone": "UTC"},
    "sending.global_paused": False,
    "sending.warmup": {"enabled": False},
}


def _snap(**overrides: object) -> SendingSnapshot:
    return SendingSnapshot.from_settings({**_BASE, **overrides})


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, 10, hour, minute, tzinfo=UTC)


def test_sends_inside_window_under_caps() -> None:
    d = evaluate(_snap(), sent_today=3, sent_this_hour=1, first_send_at=None, now=_at(12))
    assert d.may_send and d.reason == "ok"


def test_outside_window_defers_to_next_open() -> None:
    d = evaluate(_snap(), sent_today=0, sent_this_hour=0, first_send_at=None, now=_at(7))
    assert not d.may_send and d.reason == "window"
    assert d.retry_at == _at(9)


def test_after_window_defers_to_tomorrow() -> None:
    d = evaluate(_snap(), sent_today=0, sent_this_hour=0, first_send_at=None, now=_at(20))
    assert not d.may_send and d.reason == "window"
    assert d.retry_at == _at(9) + timedelta(days=1)


def test_daily_cap_blocks_until_midnight() -> None:
    d = evaluate(_snap(), sent_today=20, sent_this_hour=0, first_send_at=None, now=_at(12))
    assert not d.may_send and d.reason == "daily_cap"


def test_hourly_cap_blocks_until_next_hour() -> None:
    d = evaluate(_snap(), sent_today=1, sent_this_hour=5, first_send_at=None, now=_at(12, 30))
    assert not d.may_send and d.reason == "hourly_cap"
    assert d.retry_at == _at(13)


def test_global_pause_blocks_even_forced() -> None:
    d = evaluate(
        _snap(**{"sending.global_paused": True}),
        sent_today=0,
        sent_this_hour=0,
        first_send_at=None,
        now=_at(12),
        force=True,
    )
    assert not d.may_send and d.reason == "global_paused"


def test_force_bypasses_window_and_caps() -> None:
    d = evaluate(
        _snap(),
        sent_today=99,
        sent_this_hour=99,
        first_send_at=None,
        now=_at(3),
        force=True,
    )
    assert d.may_send and d.reason == "forced"


def test_warmup_ramps_the_daily_cap() -> None:
    snap = _snap(
        **{"sending.warmup": {"enabled": True, "start_cap": 5, "step": 5, "every_days": 2}}
    )
    first = _at(9)
    assert effective_daily_cap(snap, first_send_at=first, now=first) == 5
    assert effective_daily_cap(snap, first_send_at=first, now=first + timedelta(days=2)) == 10
    assert effective_daily_cap(snap, first_send_at=first, now=first + timedelta(days=30)) == 20
