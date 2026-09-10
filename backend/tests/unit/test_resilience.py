"""Unit tests for the circuit breaker + retry helper (M11, ADR-033)."""

from __future__ import annotations

import pytest

from app.core.resilience import (
    CircuitBreaker,
    CircuitOpenError,
    all_breakers,
    reset_breakers,
    retry_async,
)


@pytest.fixture(autouse=True)
def _clean() -> None:
    reset_breakers()


class Boom(RuntimeError):
    pass


async def test_breaker_opens_after_fail_max_then_fast_fails() -> None:
    b = CircuitBreaker("t", fail_max=3, reset_after=60.0)

    async def fail() -> None:
        raise Boom("nope")

    for _ in range(3):
        with pytest.raises(Boom):
            await b.call(fail)

    assert b.state == "open"
    with pytest.raises(CircuitOpenError):
        await b.call(fail)  # no longer calls through


async def test_breaker_half_opens_and_recovers() -> None:
    b = CircuitBreaker("t2", fail_max=1, reset_after=0.0)

    async def fail() -> None:
        raise Boom()

    with pytest.raises(Boom):
        await b.call(fail)
    assert b.state in ("open", "half_open")  # reset_after=0 -> immediately half_open

    async def ok() -> str:
        return "ok"

    assert await b.call(ok) == "ok"
    assert b.state == "closed"


async def test_count_as_failure_narrows_what_trips_the_breaker() -> None:
    b = CircuitBreaker("t3", fail_max=2, reset_after=60.0)

    async def bad_response() -> None:
        raise ValueError("malformed")

    for _ in range(5):
        with pytest.raises(ValueError, match="malformed"):
            await b.call(bad_response, count_as_failure=Boom)
    assert b.state == "closed"  # ValueError never counted


async def test_retry_async_retries_then_succeeds() -> None:
    calls = {"n": 0}

    async def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise Boom()
        return "done"

    assert await retry_async(flaky, retry_on=Boom, attempts=5, base_seconds=0.0) == "done"
    assert calls["n"] == 3


async def test_retry_async_reraises_after_exhaustion() -> None:
    async def always_fails() -> None:
        raise Boom("still broken")

    with pytest.raises(Boom, match="still broken"):
        await retry_async(always_fails, retry_on=Boom, attempts=2, base_seconds=0.0)


async def test_all_breakers_reports_state() -> None:
    b = CircuitBreaker("observed", fail_max=1, reset_after=60.0)

    async def fail() -> None:
        raise Boom()

    with pytest.raises(Boom):
        await b.call(fail)

    names = {s.name: s for s in all_breakers()}
    assert names["observed"].state == "open"
    assert names["observed"].trips == 1
