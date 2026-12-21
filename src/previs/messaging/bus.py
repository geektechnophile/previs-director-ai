from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from previs.config.settings import settings


class KafkaEventEnvelope(BaseModel):
    event_id: str = ""
    topic: str = ""
    key: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


EventHandler = Callable[[KafkaEventEnvelope], Awaitable[None]]


class BaseEventBus(ABC):
    """Broker-agnostic pub/sub contract for event orchestration."""

    @abstractmethod
    async def start(self) -> None:
        raise NotImplementedError

    @abstractmethod
    async def stop(self) -> None:
        raise NotImplementedError

    @abstractmethod
    async def publish(
        self,
        topic: str,
        envelope: KafkaEventEnvelope | dict[str, Any],
        key: str | None = None,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    async def subscribe(
        self,
        topics: list[str],
        group_id: str,
        handler: EventHandler,
    ) -> None:
        raise NotImplementedError


_bus_instance: BaseEventBus | None = None


def get_event_bus(backend_override: str | None = None) -> BaseEventBus:
    global _bus_instance
    backend = (backend_override or settings.event_bus_backend or "memory").strip().lower()

    if _bus_instance is not None and backend_override is None:
        return _bus_instance

    if backend in ("memory", "inmemory", "local_memory"):
        from previs.messaging.adapters.memory_adapter import InMemoryEventBus

        bus: BaseEventBus = InMemoryEventBus()
    else:
        raise ValueError(f"Unsupported event bus backend '{backend}' in lean agent mode.")

    if backend_override is None:
        _bus_instance = bus
    return bus


def reset_event_bus() -> None:
    global _bus_instance
    _bus_instance = None
