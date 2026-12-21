import pytest

from previs.agents.controller import AgentController
from previs.agents.events import get_agent_telemetry_collector
from previs.agents.metrics import load_agent_run_metrics
from previs.agents.overview import build_agent_run_overview
from previs.agents.replay import build_agent_replay

SCREENPLAY = """\
INT. ABANDONED WAREHOUSE - NIGHT
MARA pushes a cracked lantern across the floor.
Mara stops and listens.
"""


async def test_full_agent_loop_completes_with_placeholder_renderer():
    # Attach telemetry before the run so lifecycle events are recorded.
    collector = get_agent_telemetry_collector()
    await collector.ensure_attached()

    controller = AgentController(
        run_id="run_e2e",
        project_id="proj_1",
        max_steps=24,
        max_budget_usd=1.0,
    )
    result = await controller.run_loop(
        goal="Build a storyboard animatic.",
        initial_args={"screenplay_text": SCREENPLAY, "default_frame_count": 2},
    )

    assert result.final_status == "completed"
    assert result.animatic_ready is True
    assert result.steps_executed >= 5
    assert 0 < result.spent_budget_usd <= 1.0
    assert result.state.scenes_count == 1
    assert result.state.frames_count == 2

    replay = await build_agent_replay("run_e2e")
    assert replay is not None
    assert replay.steps_count == result.state.step_count
    assert replay.animatic_ready is True

    overview = await build_agent_run_overview("run_e2e")
    assert overview is not None
    assert overview.status == "completed"
    assert overview.continuity.healthy is True

    metrics = await load_agent_run_metrics("run_e2e")
    assert metrics is not None
    assert metrics.tool_calls_by_name["plan_scenes_and_shots"] == 1
    assert metrics.tool_calls_by_name["generate_or_regen_frame"] == 2
    assert metrics.tool_calls_by_name["lock_scene_continuity"] == 1
    assert metrics.tool_calls_by_name["build_animatic_manifest"] == 1
    assert metrics.remaining_budget_usd == pytest.approx(
        metrics.max_budget_usd - metrics.spent_budget_usd
    )

    snap = await collector.get_snapshot("run_e2e")
    assert snap is not None
    assert snap.events_recorded >= 3  # loop_started, tool_executed..., loop_completed


async def test_budget_kill_switch_stops_loop():
    controller = AgentController(
        run_id="run_broke",
        project_id="proj_1",
        max_steps=24,
        max_budget_usd=0.001,  # cheapest real tool costs more than this
    )
    result = await controller.run_loop(
        initial_args={"screenplay_text": SCREENPLAY},
    )
    assert result.final_status == "budget_exhausted"
    assert result.animatic_ready is False
    assert result.spent_budget_usd <= 0.001
