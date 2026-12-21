import asyncio
from typing import Any

import pytest

from previs.agents import (
    AgentAction,
    AgentController,
    AgentDecision,
    AgentRunState,
    build_agent_replay,
    build_agent_run_overview,
    default_dynamic_planner,
    get_agent_telemetry_collector,
    inspect_agent_continuity,
    query_agent_events,
)
from previs.flow_adapters import registry as flow_registry
from previs.flow_adapters.registry import resolve_persistence_adapter


@pytest.mark.asyncio
async def test_dynamic_loop_completes_and_regenerates_rejected_frame(tmp_path: Any, monkeypatch: Any) -> None:
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path / "dynamic_agent_data"))
    monkeypatch.setenv("PERSISTENCE_ADAPTER", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://invalid:invalid@127.0.0.1:59999/nonexistent")
    monkeypatch.setenv("MINIO_ENDPOINT", "http://127.0.0.1:59998")
    flow_registry._ADAPTER_CACHE.clear()

    collector = get_agent_telemetry_collector()
    collector._by_run.clear()
    collector._subscribed = False
    await collector.ensure_attached()

    store = resolve_persistence_adapter()
    run_id = "run_dynamic_001"
    project_id = "proj_dynamic"
    script = "INT. BUNKER - NIGHT\n[FRAME_COUNT:2]\nWide shot of command table.\nClose-up of radar."

    ctrl = AgentController(
        run_id=run_id,
        project_id=project_id,
        max_steps=8,
        max_budget_usd=1.0,
        planner=default_dynamic_planner,
    )
    res1 = await ctrl.run_loop(initial_args={"screenplay_text": script, "default_frame_count": 2})
    assert res1.final_status == "completed"
    assert res1.animatic_ready is True
    assert res1.spent_budget_usd > 0.0

    # Inject a rejected frame review and force a new dynamic loop pass
    await store.upsert_record(
        namespace=f"frame_reviews:{run_id}",
        record_id="rev_test_1",
        data={
            "review_id": "rev_test_1",
            "scene_id": "SC_001",
            "shot_id": "SH_002",
            "frame_id": "FRM_002",
            "decision": "rejected",
            "notes": "Radar glare too bright",
        },
    )
    await store.delete_record(namespace=f"animatic:{run_id}", record_id=f"animatic_{run_id}")

    res2 = await ctrl.run_loop()
    assert res2.final_status == "completed"
    assert res2.animatic_ready is True
    tools_used = [rec.decision.action.tool_name for rec in res2.state.history if rec.decision.action is not None]
    assert "generate_or_regen_frame" in tools_used
    assert "build_animatic_manifest" in tools_used

    continuity = await inspect_agent_continuity(run_id=run_id)
    assert continuity.total_scenes >= 1
    assert continuity.rejected_frames_count == 0

    overview = await build_agent_run_overview(run_id=run_id)
    assert overview is not None
    assert overview.animatic_ready is True

    replay = await build_agent_replay(run_id=run_id)
    assert replay is not None
    assert replay.steps_count == len(res2.state.history)
    assert replay.final_status == "completed"

    await asyncio.sleep(0.02)
    snap = await collector.get_snapshot(run_id=run_id)
    assert snap is not None
    assert snap.events_recorded >= 1

    ev_report = await query_agent_events(run_id=run_id, limit=50)
    assert ev_report is not None
    assert ev_report.total_recorded >= 1


@pytest.mark.asyncio
async def test_dynamic_loop_escalates_on_stalled_progress(tmp_path: Any, monkeypatch: Any) -> None:
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path / "dynamic_stall_data"))
    flow_registry._ADAPTER_CACHE.clear()

    async def _stalling_planner(state: AgentRunState, obs: dict[str, Any]) -> AgentDecision:
        return AgentDecision(
            status="continue",
            action=AgentAction(tool_name="inspect_run_state", arguments={}, rationale="No-op inspect"),
            reason="Stalling loop test",
        )

    ctrl = AgentController(
        run_id="run_stall_001",
        project_id="proj_stall",
        max_steps=8,
        max_budget_usd=1.0,
        planner=_stalling_planner,
    )
    res = await ctrl.run_loop(initial_args={"screenplay_text": "INT. LAB - DAY\nSingle frame.", "default_frame_count": 1})
    assert res.final_status == "escalated"
