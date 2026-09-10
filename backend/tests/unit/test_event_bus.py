"""Unit tests for the in-process domain-event bus (M9, ADR-031)."""

from __future__ import annotations

from app.core.events import ALL_EVENTS, DomainEvent, EventBus


def test_wildcard_and_named_handlers_both_fire() -> None:
    bus = EventBus()
    seen: list[str] = []
    bus.subscribe("*", lambda e, _s: seen.append(f"*:{e.name}"))
    bus.subscribe("email_sent", lambda e, _s: seen.append(f"named:{e.name}"))

    bus.publish(DomainEvent(name="email_sent"), session=None)  # type: ignore[arg-type]
    bus.publish(DomainEvent(name="positive_reply"), session=None)  # type: ignore[arg-type]

    assert seen == ["named:email_sent", "*:email_sent", "*:positive_reply"]


def test_a_raising_handler_does_not_break_the_publish() -> None:
    bus = EventBus()
    calls: list[str] = []

    def boom(_e: DomainEvent, _s: object) -> None:
        raise RuntimeError("consumer is broken")

    bus.subscribe("*", boom)
    bus.subscribe("*", lambda e, _s: calls.append(e.name))

    bus.publish(DomainEvent(name="internship_discovered"), session=None)  # type: ignore[arg-type]

    assert calls == ["internship_discovered"]


def test_clear_removes_all_handlers() -> None:
    bus = EventBus()
    calls: list[str] = []
    bus.subscribe("*", lambda e, _s: calls.append(e.name))
    bus.clear()
    bus.publish(DomainEvent(name="email_sent"), session=None)  # type: ignore[arg-type]
    assert calls == []


def test_all_events_vocabulary_is_complete() -> None:
    assert len(ALL_EVENTS) == 14
    assert len(set(ALL_EVENTS)) == 14
