import asyncio
import logging
from collections import defaultdict
from previs.messaging.bus import BaseEventBus, EventHandler
from previs.messaging.bus import KafkaEventEnvelope

logger = logging.getLogger("previs.bus.memory")


class InMemoryEventBus(BaseEventBus):
    """Lightweight in-memory broker adapter for local testing without external Kafka."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[EventHandler]] = defaultdict(list)
        self._queues: dict[EventHandler, asyncio.Queue[KafkaEventEnvelope]] = {}
        self._tasks: list[asyncio.Task] = []
        self.published_events: list[tuple[str, KafkaEventEnvelope]] = []

    async def start(self) -> None:
        logger.info("[InMemoryEventBus] Started")

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
            self._tasks.clear()
        self._queues.clear()

    async def publish(
        self,
        topic: str,
        envelope: KafkaEventEnvelope,
        key: str | None = None,
    ) -> None:
        self.published_events.append((topic, envelope))
        for handler in self._subscribers.get(topic, []):
            q = self._queues.get(handler)
            if q is not None:
                await q.put(envelope)

    async def subscribe(
        self,
        topics: list[str],
        group_id: str,
        handler: EventHandler,
    ) -> None:
        q: asyncio.Queue[KafkaEventEnvelope] = asyncio.Queue()
        self._queues[handler] = q
        for topic in topics:
            self._subscribers[topic].append(handler)

        async def _worker() -> None:
            try:
                while True:
                    envelope = await q.get()
                    await handler(envelope)
                    q.task_done()
            except asyncio.CancelledError:
                pass

        self._tasks.append(asyncio.create_task(_worker()))