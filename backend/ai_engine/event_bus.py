# backend/ai_engine/event_bus.py
"""EventBus — hook bus для плагин-механизмов.

P0 capability: ядро зовёт hooks на lifecycle-событиях:
  - "request"   — перед отправкой запроса модели (on_request)
  - "session"   — при создании/обновлении чата (on_session)
  - "shutdown"  — atexit, cleanup (on_shutdown)

Плагин подписывается через ctx.events.on(event_name, handler).
Ядро извещает через emit(). Ошибки в handler'ах не роняют ядро.
"""
from __future__ import annotations
import logging
import threading
from typing import Any, Callable

log = logging.getLogger(__name__)


class EventBus:
    """Simple synchronous event bus.

    Handlers are called in registration order. Exceptions are caught and
    logged, never propagated (fault isolation, Ф7).
    """

    def __init__(self) -> None:
        self._listeners: dict[str, list[Callable]] = {}
        self._lock = threading.Lock()

    def on(self, event: str, handler: Callable) -> None:
        """Subscribe to an event. handler receives the event payload."""
        with self._lock:
            if event not in self._listeners:
                self._listeners[event] = []
            self._listeners[event].append(handler)

    def off(self, event: str, handler: Callable | None = None) -> int:
        """Unsubscribe. If handler is None, remove all for event. Returns count."""
        with self._lock:
            if event not in self._listeners:
                return 0
            if handler is None:
                n = len(self._listeners[event])
                del self._listeners[event]
                return n
            lst = self._listeners[event]
            n = 0
            while handler in lst:
                lst.remove(handler)
                n += 1
            return n

    def emit(self, event: str, *args: Any, **kwargs: Any) -> int:
        """Emit an event. All handlers are called; exceptions are logged.
        Returns the number of handlers that ran successfully.
        """
        with self._lock:
            handlers = list(self._listeners.get(event, []))
        ok = 0
        for h in handlers:
            try:
                h(*args, **kwargs)
                ok += 1
            except Exception as e:
                log.warning("event_bus: handler for %r raised: %s", event, e)
        if handlers:
            log.debug("event_bus: emitted %r to %d handler(s), %d ok", event, len(handlers), ok)
        return ok

    def listeners(self, event: str) -> list[Callable]:
        with self._lock:
            return list(self._listeners.get(event, []))

    def clear(self) -> None:
        with self._lock:
            self._listeners.clear()
