"""In-process event bus.

Agents publish lifecycle events (``agent.loop_started``,
``agent.tool_executed``, ...) and subscribers (e.g. the telemetry
collector) receive an *envelope* dict::

    {"topic": str, "event_type": str, "payload": dict, "timestamp_utc": str}

Delivery is sequential, in subscription order, to handlers subscribed to
the exact topic or to ``"*"``. A failing handler is logged and skipped so
telemetry can never crash the agent loop. The bus is a process singleton
(:func:`get_event_bus`); :func:`reset_event_bus` clears subscriptions *in
place* so objects that already grabbed the bus keep working (tests use it).
"""

from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

EventHandler = Callable[[dict[str, Any]], Awaitable[None] | None]
WILDCARD_TOPIC = "*"


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, list[tuple[str | None, EventHandler]]] = {}

    def subscribe(
        self,
        topics: str | list[str] | tuple[str, ...],
        group_or_handler: str | EventHandler,
        handler: EventHandler | None = None,
    ) -> EventHandler:
        """Subscribe ``handler`` to one or more topics.

        Accepts ``subscribe(topic, handler)`` as well as the grouped form
        ``subscribe(topics, "group_name", handler)``. Re-subscribing the
        same group to the same topic replaces the previous handler instead
        of stacking duplicates.
        """
        group: str | None
        if handler is None and callable(group_or_handler):
            group, resolved = None, group_or_handler  # type: ignore[assignment]
        elif isinstance(group_or_handler, str) and callable(handler):
            group, resolved = group_or_handler, handler
        else:
            raise TypeError("subscribe expects (topic, handler) or (topics, group, handler)")
        topic_list = [topics] if isinstance(topics, str) else list(topics)
        for topic in topic_list:
            entries = self._subscribers.setdefault(topic, [])
            if group is not None:
                entries[:] = [(g, h) for g, h in entries if g != group]
            entries.append((group, resolved))
        return resolved

    def unsubscribe(self, handler: EventHandler) -> int:
        """Remove every subscription for ``handler``; return how many were removed."""
        removed = 0
        for topic, entries in self._subscribers.items():
            before = len(entries)
            self._subscribers[topic] = [(g, h) for g, h in entries if h is not handler]
            removed += before - len(self._subscribers[topic])
        return removed

    def subscriber_count(self, topic: str | None = None) -> int:
        if topic is not None:
            return len(self._subscribers.get(topic, []))
        return sum(len(entries) for entries in self._subscribers.values())

    def clear_subscribers(self) -> None:
        self._subscribers.clear()

    async def publish(
        self,
        topic: str,
        payload: dict[str, Any] | None = None,
        **extra: Any,
    ) -> dict[str, Any]:
        """Deliver ``payload`` to subscribers of ``topic`` (and ``"*"``)."""
        merged: dict[str, Any] = dict(payload or {})
        merged.update(extra)
        envelope: dict[str, Any] = {
            "topic": topic,
            "event_type": topic,
            "payload": merged,
            "timestamp_utc": datetime.now(UTC).isoformat(),
        }
        handlers = [
            handler
            for handler in (
                *(h for _, h in self._subscribers.get(topic, [])),
                *(h for _, h in self._subscribers.get(WILDCARD_TOPIC, [])),
            )
        ]
        for handler in handlers:
            try:
                result = handler(envelope)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                logger.warning(
                    "Event handler %r failed for topic %r", handler, topic, exc_info=True
                )
        return envelope


_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus


def reset_event_bus() -> None:
    """Clear all subscriptions on the singleton bus (primarily for tests)."""
    get_event_bus().clear_subscribers()


__all__ = [
    "WILDCARD_TOPIC",
    "EventBus",
    "EventHandler",
    "get_event_bus",
    "reset_event_bus",
]
