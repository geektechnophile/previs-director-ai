import asyncio
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from previs.flow_adapters.registry import resolve_persistence_adapter
from previs.messaging.bus import get_event_bus

AGENT_EVENT_TOPICS: tuple[str, ...] = (
    "agent.loop_started",
    "agent.decision",
    "agent.tool_executed",
    "agent.loop_completed",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentTelemetrySnapshot(BaseModel):
    run_id: str
    events_recorded: int = 0
    decisions_count: int = 0
    tool_executions_count: int = 0
    total_estimated_cost_usd: float = 0.0
    last_status: str | None = None
    last_tool_name: str | None = None
    updated_at_utc: str = Field(default_factory=_utc_now_iso)
    events: list[dict[str, Any]] = Field(default_factory=list)


class AgentTelemetryCollector:
    """Subscribes to agent lifecycle events on EventBus and persists run telemetry."""

    def __init__(self) -> None:
        self._subscribed = False
        self._attached_loop_id: int | None = None
        self._attached_bus_id: int | None = None
        self._by_run: dict[str, AgentTelemetrySnapshot] = {}

    def _current_loop_id(self) -> int | None:
        try:
            return id(asyncio.get_running_loop())
        except RuntimeError:
            return None

    async def ensure_attached(self) -> None:
        bus = get_event_bus()
        loop_id = self._current_loop_id()
        if (
            self._subscribed
            and self._attached_bus_id == id(bus)
            and self._attached_loop_id == loop_id
        ):
            return

        subscribe_fn = getattr(bus, "subscribe", None)
        if callable(subscribe_fn):
            async def _on_envelope(envelope: Any) -> None:
                if isinstance(envelope, dict):
                    raw_payload = envelope.get("payload")
                    data = dict(raw_payload) if isinstance(raw_payload, dict) else dict(envelope)
                    if "event_topic" not in data and envelope.get("topic"):
                        data["event_topic"] = envelope["topic"]
                else:
                    raw_payload = getattr(envelope, "payload", None)
                    data = dict(raw_payload) if isinstance(raw_payload, dict) else {}
                    topic_attr = getattr(envelope, "event_type", None) or getattr(envelope, "topic", None)
                    if topic_attr and "event_topic" not in data:
                        data["event_topic"] = topic_attr
                await self.handle_event(data)

            try:
                res = subscribe_fn(list(AGENT_EVENT_TOPICS), "agent_telemetry_collector", _on_envelope)
                if asyncio.iscoroutine(res):
                    await res
            except TypeError:
                for topic in AGENT_EVENT_TOPICS:
                    try:
                        res = subscribe_fn(topic, _on_envelope)
                        if asyncio.iscoroutine(res):
                            await res
                    except TypeError:
                        pass

        self._subscribed = True
        self._attached_bus_id = id(bus)
        self._attached_loop_id = loop_id

    def attach_to_bus(self) -> None:
        bus = get_event_bus()
        loop_id = self._current_loop_id()
        if (
            self._subscribed
            and self._attached_bus_id == id(bus)
            and self._attached_loop_id == loop_id
        ):
            return
        if loop_id is not None:
            asyncio.create_task(self.ensure_attached())

    async def handle_event(self, payload: dict[str, Any] | None = None, **kwargs: Any) -> AgentTelemetrySnapshot | None:
        event_data: dict[str, Any] = dict(payload or {})
        for k, v in kwargs.items():
            if k not in event_data:
                event_data[k] = v

        run_id = str(event_data.get("run_id") or "").strip()
        if not run_id:
            return None

        snap = self._by_run.get(run_id)
        if snap is None:
            existing = await resolve_persistence_adapter().get_record(
                namespace="agent_telemetry",
                record_id=run_id,
            )
            if isinstance(existing, dict):
                snap = AgentTelemetrySnapshot.model_validate(existing)
            else:
                snap = AgentTelemetrySnapshot(run_id=run_id)

        topic = str(event_data.get("event_topic") or event_data.get("topic") or "agent.event")
        entry = {
            "topic": topic,
            "timestamp_utc": str(event_data.get("timestamp_utc") or _utc_now_iso()),
            "payload": event_data,
        }
        snap.events.append(entry)
        snap.events_recorded = len(snap.events)

        tool_val = event_data.get("tool_name") or event_data.get("tool")
        if tool_val:
            snap.tool_executions_count += 1
            snap.last_tool_name = str(tool_val)

        if "step" in event_data and "status" in event_data:
            snap.decisions_count += 1

        status_val = event_data.get("final_status") or event_data.get("status")
        if status_val:
            snap.last_status = str(status_val)

        cost_delta = float(event_data.get("estimated_cost_usd") or 0.0)
        if cost_delta > 0.0:
            snap.total_estimated_cost_usd = round(snap.total_estimated_cost_usd + cost_delta, 6)

        snap.updated_at_utc = _utc_now_iso()
        self._by_run[run_id] = snap

        await resolve_persistence_adapter().upsert_record(
            namespace="agent_telemetry",
            record_id=run_id,
            data=snap.model_dump(mode="json"),
        )
        return snap

    async def get_snapshot(self, run_id: str) -> AgentTelemetrySnapshot | None:
        await self.ensure_attached()
        await asyncio.sleep(0.01)
        if run_id in self._by_run:
            return self._by_run[run_id]
        raw = await resolve_persistence_adapter().get_record(namespace="agent_telemetry", record_id=run_id)
        if isinstance(raw, dict):
            snap = AgentTelemetrySnapshot.model_validate(raw)
            self._by_run[run_id] = snap
            return snap
        return None


_COLLECTOR: AgentTelemetryCollector | None = None


def get_agent_telemetry_collector() -> AgentTelemetryCollector:
    global _COLLECTOR
    if _COLLECTOR is None:
        _COLLECTOR = AgentTelemetryCollector()
    _COLLECTOR.attach_to_bus()
    return _COLLECTOR
