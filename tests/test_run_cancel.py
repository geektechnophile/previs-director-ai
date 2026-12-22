"""Cooperative cancel: the run loop stops between steps when the cancel
flag is set (drives the Start/Stop morph button in the studio UI)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from previs.agents.controller import AgentController
from previs.agents.state import AgentAction, AgentDecision
from previs.api.pause_state import is_cancel_requested, request_cancel


def _decision(status: str) -> AgentDecision:
    if status == "finish":
        return AgentDecision(status="finish", reason="test")
    return AgentDecision(
        status="continue",
        action=AgentAction(tool_name="inspect_run_state", arguments={}, rationale="test", agent="test"),
        reason="test",
    )


async def test_cancel_flag_stops_loop_between_steps() -> None:
    run_id = "run_cancel_mid"

    calls = {"n": 0}

    async def planner(state, obs) -> AgentDecision:
        # Simulate the user pressing Stop mid-run (after two real steps).
        calls["n"] += 1
        if calls["n"] >= 2:
            request_cancel(run_id)
        return _decision("continue")

    ctrl = AgentController(
        run_id=run_id,
        project_id="proj_cancel",
        max_steps=50,
        max_budget_usd=10.0,
        planner=planner,
    )
    result = await ctrl.run_loop()
    assert result.final_status == "cancelled"
    assert 1 <= result.steps_executed <= 4
    assert is_cancel_requested(run_id) is True


async def test_stale_cancel_flag_cleared_on_fresh_run() -> None:
    run_id = "run_cancel_stale"
    request_cancel(run_id)
    assert is_cancel_requested(run_id) is True

    async def planner(state, obs) -> AgentDecision:
        return _decision("finish")

    ctrl = AgentController(
        run_id=run_id,
        project_id="proj_cancel",
        max_steps=5,
        max_budget_usd=10.0,
        planner=planner,
    )
    result = await ctrl.run_loop()
    # Stale flag was cleared at loop start: run completes normally.
    assert result.final_status == "completed"
    assert is_cancel_requested(run_id) is False


def test_cancel_endpoint_sets_flag() -> None:
    from previs.api.app import app

    with TestClient(app) as client:
        resp = client.post("/runs/rtc_cancel/agent/cancel")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["cancel_requested"] is True
    assert body["status"] == "cancelling"
