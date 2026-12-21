from pathlib import Path

import pytest

from previs.agents.events import get_agent_telemetry_collector
from previs.agents.events_stream import query_agent_events
from previs.flow_adapters.registry import (
    JsonFilePersistenceAdapter,
    resolve_persistence_adapter,
    set_persistence_adapter,
)
from previs.messaging.bus import EventBus


async def test_in_memory_persistence_crud_and_isolation():
    store = resolve_persistence_adapter()
    assert await store.get_record("ns", "missing") is None

    await store.upsert_record("ns", "r1", {"id": "r1", "n": 1})
    fetched = await store.get_record("ns", "r1")
    assert fetched == {"id": "r1", "n": 1}

    # Mutating the returned dict must not corrupt the stored record
    fetched["n"] = 999  # type: ignore[index]
    assert (await store.get_record("ns", "r1"))["n"] == 1  # type: ignore[index]

    await store.upsert_record("ns", "r2", {"id": "r2", "n": 2})
    assert {r["id"] for r in await store.list_records("ns")} == {"r1", "r2"}

    assert await store.delete_record("ns", "r1") is True
    assert await store.delete_record("ns", "r1") is False
    assert await store.get_record("ns", "r1") is None


async def test_json_file_persistence_roundtrip(tmp_path: Path):
    store = JsonFilePersistenceAdapter(tmp_path / "store")
    set_persistence_adapter(store)
    try:
        await store.upsert_record("vault:run_1", "SC_001", {"scene_id": "SC_001"})
        assert await store.get_record("vault:run_1", "SC_001") == {"scene_id": "SC_001"}
        assert len(await store.list_records("vault:run_1")) == 1
        assert await store.delete_record("vault:run_1", "SC_001") is True
        assert await store.list_records("vault:run_1") == []
    finally:
        set_persistence_adapter(None)


async def test_event_bus_delivers_envelope_and_survives_bad_handlers():
    bus = EventBus()
    seen: list[dict] = []

    async def good(envelope):
        seen.append(envelope)

    def broken(envelope):  # sync handler that raises
        raise RuntimeError("boom")

    bus.subscribe("agent.tool_executed", good)
    bus.subscribe(["agent.tool_executed"], "broken-group", broken)
    bus.subscribe("*", "wild", good)

    envelope = await bus.publish("agent.tool_executed", {"run_id": "run_1", "tool_name": "x"})
    assert envelope["topic"] == "agent.tool_executed"
    assert envelope["payload"]["tool_name"] == "x"
    # good handler got the exact topic + the wildcard copy; broken one was skipped
    assert len(seen) == 2


async def test_telemetry_collector_and_event_query():
    collector = get_agent_telemetry_collector()
    await collector.ensure_attached()

    await collector.handle_event(
        {"run_id": "run_t", "event_topic": "agent.loop_started", "status": "running"}
    )
    await collector.handle_event(
        {
            "run_id": "run_t",
            "event_topic": "agent.tool_executed",
            "step": 2,
            "status": "ok",
            "tool_name": "generate_or_regen_frame",
            "estimated_cost_usd": 0.015,
        }
    )

    snap = await collector.get_snapshot("run_t")
    assert snap is not None
    assert snap.events_recorded == 2
    assert snap.tool_executions_count == 1
    assert snap.total_estimated_cost_usd == pytest.approx(0.015)

    report = await query_agent_events("run_t", topic="agent.tool_executed", min_step=2)
    assert report is not None
    assert report.total_recorded == 2
    assert report.matched_count == 1
    assert report.events[0].tool_name == "generate_or_regen_frame"

    assert await query_agent_events("nope") is None
