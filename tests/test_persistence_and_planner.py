from __future__ import annotations

import pytest

from previs.agents.llm_planner import PlannerUnavailableError, model_driven_planner
from previs.agents.planner import default_dynamic_planner
from previs.agents.state import AgentRunState
from previs.agents.tool_registry import ToolValidationError, validate_tool_call
from previs.config.settings import settings
from previs.flow_adapters.registry import (
    PersistenceConflictError,
    SQLitePersistenceAdapter,
)


@pytest.mark.asyncio
async def test_sqlite_cas_conflict_and_versioning(tmp_path):
    adapter = SQLitePersistenceAdapter(db_path=tmp_path / "state.db")
    await adapter.upsert_record("ns", "rec1", {"v": 1})
    record, version = await adapter.get_record_with_version("ns", "rec1")
    assert record == {"v": 1} and version == 1
    await adapter.upsert_record_cas("ns", "rec1", {"v": 2}, expected_version=1)
    with pytest.raises(PersistenceConflictError):
        await adapter.upsert_record_cas("ns", "rec1", {"v": 3}, expected_version=1)


@pytest.mark.asyncio
async def test_outbox_and_jobs_roundtrip(tmp_path):
    adapter = SQLitePersistenceAdapter(db_path=tmp_path / "state.db")
    await adapter.upsert_record_with_outbox("ns", "rec2", {"v": 1}, "agent.tool_executed", {"step": 1})
    pending = await adapter.fetch_pending_outbox(topic="agent.tool_executed")
    assert len(pending) == 1 and pending[0]["payload"]["step"] == 1

    adapter.put_job_sync(
        {
            "job_id": "job_1",
            "run_id": "run_1",
            "job_type": "phase1_extract_and_generate",
            "status": "completed",
            "progress": 1.0,
            "error": None,
            "result": {"ok": True},
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }
    )
    job = adapter.get_job_sync("job_1")
    assert job is not None and job["status"] == "completed" and job["result"] == {"ok": True}


@pytest.mark.asyncio
async def test_sqlite_survives_reopen(tmp_path):
    db = tmp_path / "state.db"
    adapter = SQLitePersistenceAdapter(db_path=db)
    await adapter.upsert_record("agent_runs", "run_x", {"status": "running", "step_count": 3})
    reopened = SQLitePersistenceAdapter(db_path=db)
    record = await reopened.get_record("agent_runs", "run_x")
    assert record is not None and record["step_count"] == 3


def test_unknown_tool_and_missing_args_fail():
    with pytest.raises(ToolValidationError):
        validate_tool_call("definitely_not_a_tool", {})
    with pytest.raises(ToolValidationError):
        validate_tool_call("generate_or_regen_frame", {"scene_id": "SC_001"})


@pytest.mark.asyncio
async def test_deterministic_planner_first_decision_is_parse():
    state = AgentRunState(run_id="run_p", project_id="proj_p")
    decision = await default_dynamic_planner(state, {"screenplay_text": "INT. LAB - DAY\nWide shot."})
    assert decision.status == "continue"
    assert decision.action is not None and decision.action.tool_name == "plan_scenes_and_shots"
    assert decision.planner_source == "deterministic"


@pytest.mark.asyncio
async def test_llm_planner_fallback_is_labelled(monkeypatch):
    monkeypatch.setattr(settings, "llm_base_url", "http://127.0.0.1:9")
    monkeypatch.setattr(settings, "llm_timeout_s", 1.0)
    monkeypatch.setattr(settings, "require_real_llm", False)
    state = AgentRunState(run_id="run_llm", project_id="proj_llm")
    decision = await model_driven_planner(state, {"screenplay_text": "INT. LAB - DAY\nWide shot."})
    assert decision.planner_source == "deterministic_fallback"
    assert decision.fallback_reason


@pytest.mark.asyncio
async def test_llm_planner_strict_mode_raises(monkeypatch):
    monkeypatch.setattr(settings, "llm_base_url", "http://127.0.0.1:9")
    monkeypatch.setattr(settings, "llm_timeout_s", 1.0)
    monkeypatch.setattr(settings, "require_real_llm", True)
    state = AgentRunState(run_id="run_llm2", project_id="proj_llm2")
    with pytest.raises(PlannerUnavailableError):
        await model_driven_planner(state, {})


@pytest.mark.asyncio
async def test_batch_runs_bounded_parallelism():
    from previs.agents.batch import execute_batch_agent_runs

    script = "INT. LAB - DAY\nWide shot of the lab."
    report = await execute_batch_agent_runs(
        "batch_test",
        [
            {"run_id": "batch_run_a", "project_id": "p", "screenplay_text": script, "max_steps": 16, "max_budget_usd": 1.0},
            {"run_id": "batch_run_b", "project_id": "p", "screenplay_text": script, "max_steps": 16, "max_budget_usd": 1.0},
        ],
        max_concurrency=2,
    )
    assert report.total_runs == 2
    assert report.completed_runs == 2
    assert [r.run_id for r in report.results] == ["batch_run_a", "batch_run_b"]
