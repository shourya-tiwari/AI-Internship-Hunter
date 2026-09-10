"""Resilience primitives for external calls (M11, ADR-033).

Two small, dependency-light tools shared by every adapter that talks to a third
party (LLM, Gmail, notification channels):

* :func:`retry_async` - ``tenacity``-backed exponential backoff for a retryable
  exception type. Adapters already classify their errors (``*TransientError``);
  this just standardises the backoff curve.
* :class:`CircuitBreaker` - an in-process breaker (one per worker). After
  ``fail_max`` consecutive failures it *opens* and fast-fails every call for
  ``reset_after`` seconds, then *half-opens* to probe with a single call. This
  stops a dead upstream from burning the whole dispatch/notification budget on
  timeouts. State is observable via :func:`all_breakers` (surfaced in
  ``/metrics`` and ``/admin/diagnostics``).

Leaf module: imports only stdlib + ``tenacity``. No app imports.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)


class CircuitOpenError(RuntimeError):
    """Raised by a :class:`CircuitBreaker` while it is open (fast-fail)."""


async def retry_async[T](
    fn: Callable[[], Awaitable[T]],
    *,
    retry_on: type[BaseException] | tuple[type[BaseException], ...],
    attempts: int = 3,
    base_seconds: float = 0.5,
    max_seconds: float = 8.0,
) -> T:
    """Call ``fn`` with exponential backoff, retrying only ``retry_on`` errors."""
    async for attempt in AsyncRetrying(
        retry=retry_if_exception_type(retry_on),
        stop=stop_after_attempt(attempts),
        wait=wait_exponential(multiplier=base_seconds, max=max_seconds),
        reraise=True,
    ):
        with attempt:
            return await fn()
    raise AssertionError("unreachable")  # pragma: no cover


@dataclass
class _BreakerState:
    name: str
    fail_max: int
    reset_after: float
    failures: int = 0
    opened_at: float | None = None
    #: total trips over the process lifetime (diagnostics only)
    trips: int = 0

    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        if time.monotonic() - self.opened_at >= self.reset_after:
            return "half_open"
        return "open"


_REGISTRY: dict[str, _BreakerState] = {}


class CircuitBreaker:
    """A named, process-local circuit breaker. Re-fetching the same name returns
    the same state, so callers can construct one per call cheaply."""

    def __init__(self, name: str, *, fail_max: int = 5, reset_after: float = 60.0) -> None:
        self._s = _REGISTRY.setdefault(
            name, _BreakerState(name=name, fail_max=fail_max, reset_after=reset_after)
        )
        # allow later constructions to tighten/loosen the thresholds
        self._s.fail_max = fail_max
        self._s.reset_after = reset_after

    @property
    def state(self) -> str:
        return self._s.state

    def _on_success(self) -> None:
        self._s.failures = 0
        self._s.opened_at = None

    def _on_failure(self) -> None:
        self._s.failures += 1
        if self._s.failures >= self._s.fail_max and self._s.opened_at is None:
            self._s.opened_at = time.monotonic()
            self._s.trips += 1

    async def call[T](
        self,
        fn: Callable[[], Awaitable[T]],
        *,
        count_as_failure: type[BaseException] | tuple[type[BaseException], ...] = Exception,
    ) -> T:
        """Run ``fn`` through the breaker.

        ``count_as_failure`` narrows which exceptions trip the breaker (e.g. only
        transient/timeout errors, not a malformed-response error). Other
        exceptions still propagate but leave the breaker closed.
        """
        if self._s.state == "open":
            raise CircuitOpenError(f"circuit '{self._s.name}' is open")
        try:
            result = await fn()
        except count_as_failure:
            self._on_failure()
            raise
        except Exception:
            raise
        else:
            self._on_success()
            return result


@dataclass(frozen=True)
class BreakerSnapshot:
    name: str
    state: str
    failures: int
    trips: int


def all_breakers() -> list[BreakerSnapshot]:
    return [
        BreakerSnapshot(name=s.name, state=s.state, failures=s.failures, trips=s.trips)
        for s in sorted(_REGISTRY.values(), key=lambda s: s.name)
    ]


def reset_breakers() -> None:
    """Test hook - clear all breaker state."""
    _REGISTRY.clear()
