"""Kafka relay publisher for the durable outbox.

The canonical prototype event path is the SQLite transactional outbox
(``DurableOutboxBus`` / flow-adapter outbox). When an operator configures
``KAFKA_BOOTSTRAP_SERVERS``, :func:`relay_outbox` drains pending outbox
events to a Kafka topic through a real producer client (kafka-python if
installed; a duck-typed ``send``/``produce`` producer can be injected in
tests). Without a configured broker or client library this raises
:class:`KafkaUnavailableError` — the outbox remains the source of truth
and nothing is silently dropped.
"""

from __future__ import annotations

import json
from typing import Any

from previs.config.settings import settings


class KafkaUnavailableError(RuntimeError):
    pass


class KafkaPublisher:
    def __init__(
        self,
        bootstrap_servers: str | None = None,
        producer: Any | None = None,
        default_topic: str = "previs.events",
    ) -> None:
        self.bootstrap_servers = (bootstrap_servers or getattr(settings, "kafka_bootstrap_servers", "") or "").strip()
        self.default_topic = default_topic
        self._producer = producer

    @property
    def configured(self) -> bool:
        return bool(self.bootstrap_servers or self._producer is not None)

    def _client(self) -> Any:
        if self._producer is not None:
            return self._producer
        if not self.bootstrap_servers:
            raise KafkaUnavailableError("Kafka not configured (set KAFKA_BOOTSTRAP_SERVERS)")
        try:
            from kafka import KafkaProducer  # type: ignore
        except ImportError as exc:
            raise KafkaUnavailableError(
                "kafka-python is not installed; install the kafka extra or inject a producer"
            ) from exc
        self._producer = KafkaProducer(
            bootstrap_servers=self.bootstrap_servers.split(","),
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        )
        return self._producer

    def publish(self, topic: str | None, payload: dict[str, Any]) -> None:
        client = self._client()
        target = topic or self.default_topic
        if hasattr(client, "send"):  # kafka-python
            client.send(target, payload)
            flush = getattr(client, "flush", None)
            if callable(flush):
                flush()
        elif hasattr(client, "produce"):  # confluent-kafka style
            client.produce(target, json.dumps(payload).encode("utf-8"))
            poll = getattr(client, "poll", None)
            if callable(poll):
                poll(0)
        else:
            raise KafkaUnavailableError("producer object exposes neither send() nor produce()")


def relay_outbox(publisher: KafkaPublisher, bus: Any, topic: str | None = None, limit: int = 50) -> dict[str, Any]:
    """Drain pending outbox events to Kafka; ack successes, fail the rest.

    ``bus`` is any object with the DurableOutboxBus interface
    (fetch_pending/ack/fail). Returns relayed/failed counts.
    """

    events = bus.fetch_pending(topic=topic, limit=limit)
    relayed = 0
    failed = 0
    for event in events:
        event_id = str(event.get("event_id") or "")
        try:
            publisher.publish(str(event.get("topic") or topic or publisher.default_topic), event.get("payload") or {})
            bus.ack(event_id)
            relayed += 1
        except Exception as exc:
            bus.fail(event_id, f"kafka_relay: {exc}")
            failed += 1
    return {"relayed": relayed, "failed": failed, "pending_seen": len(events)}
