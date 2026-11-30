"""Tests for event_bus.py — F4 hooks."""
from ai_engine.event_bus import EventBus


def test_on_and_emit():
    bus = EventBus()
    calls = []
    bus.on("request", lambda ctx, profile: calls.append((ctx, profile)))
    count = bus.emit("request", {"chat_mode": "coding"}, {"chat_mode": "coding"})
    assert count == 1
    assert len(calls) == 1


def test_multiple_listeners():
    bus = EventBus()
    a, b = [], []
    bus.on("session", lambda s: a.append(s))
    bus.on("session", lambda s: b.append(s))
    bus.emit("session", {"id": 1})
    assert len(a) == 1 and len(b) == 1


def test_off_specific_handler():
    bus = EventBus()
    calls = []

    def h1(s):
        calls.append("h1")

    def h2(s):
        calls.append("h2")

    bus.on("session", h1)
    bus.on("session", h2)
    bus.off("session", h1)
    bus.emit("session", {"id": 1})
    assert "h2" in calls
    assert "h1" not in calls


def test_off_all():
    bus = EventBus()
    calls = []
    bus.on("shutdown", lambda: calls.append(1))
    bus.off("shutdown")
    bus.emit("shutdown")
    assert calls == []


def test_handler_exception_does_not_crash_bus():
    """Fault isolation: a handler that raises must not crash emit."""
    bus = EventBus()
    calls = []

    def bad_handler(ctx):
        raise RuntimeError("boom")

    bus.on("request", bad_handler)
    bus.on("request", lambda ctx: calls.append(1))
    # Should not raise
    bus.emit("request", {"chat_mode": "coding"})
    # The good handler still runs
    assert 1 in calls


def test_listeners():
    bus = EventBus()
    def h1(): pass
    def h2(): pass
    bus.on("x", h1)
    bus.on("x", h2)
    assert len(bus.listeners("x")) == 2


def test_clear():
    bus = EventBus()
    bus.on("a", lambda: None)
    bus.on("b", lambda: None)
    bus.clear()
    assert len(bus.listeners("a")) == 0
    assert len(bus.listeners("b")) == 0
