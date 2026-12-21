from pathlib import Path

import pytest

from previs.agents.audit import (
    compare_agent_runs,
    load_agent_run_audit,
    record_agent_run_audit,
)
from previs.agents.batch import execute_batch_agent_runs, prune_agent_batch_runs
from previs.agents.batch_summary import classify_batch_outcomes
from previs.agents.checkpoints import load_checkpoint, save_checkpoint
from previs.agents.health import check_agent_health
from previs.agents.measurement import MeasurementAgent
from previs.agents.routing_policy import (
    dynamic_step_budget,
    next_escalation_model,
    schedule_batch_by_model,
    select_initial_model,
)
from previs.agents.run_control import check_all_gates, reset_run_artifacts
from previs.agents.structure_agent import StructureAgent
from previs.agents.workers import RenderRouterWorker, ScreenplayParserWorker, VisualCriticWorker
from previs.domain.models.asset import AssetComponent, AssetIdentity, UniversalAsset
from previs.flow_adapters.registry import resolve_persistence_adapter
from previs.services.artifact_store import resolve_contained_path


def _asset() -> UniversalAsset:
    return UniversalAsset(
        identity=AssetIdentity(asset_id="ENT_001", canonical_name="Mara", domain="biological")
    )


def test_screenplay_parser_splits_scenes_and_shots():
    worker = ScreenplayParserWorker()
    scenes = worker.parse(
        "INT. LAB - DAY\nAda runs.\nAda falls.\n\nEXT. FIELD - NIGHT\nAda sleeps.\n",
        default_frame_count=2,
    )
    assert [s.scene_id for s in scenes] == ["SC_001", "SC_002"]
    assert [sh.frame_id for s in scenes for sh in s.shots] == ["FRM_001", "FRM_002", "FRM_003"]
    assert scenes[0].shots[0].shot_id == "SH_001"


def test_visual_critic_flags_missing_and_placeholder(tmp_path: Path):
    critic = VisualCriticWorker()
    missing = critic.evaluate(tmp_path / "nope.png")
    assert missing.passed is False
    assert missing.defect_reason == "missing_artifact"

    placeholder = tmp_path / "tiny.png"
    placeholder.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x00\x00\x00\x00\x00IDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    scored = critic.evaluate(placeholder)
    assert scored.passed is False  # 1x1 placeholder is honestly low quality


def test_render_router_uses_placeholder_adapter(tmp_path: Path):
    out = tmp_path / "frame.png"
    meta = RenderRouterWorker().render(
        out_path=out,
        scene_id="SC_001",
        shot_id="SH_001",
        frame_id="FRM_001",
        prompt="test frame",
        revision=1,
    )
    assert out.is_file()
    assert meta["is_placeholder"] is True
    assert meta["adapter"] == "local_placeholder"


def test_measurement_agent_validation():
    agent = MeasurementAgent()
    asset = _asset()
    with pytest.raises(ValueError):
        agent.set_dimension(asset, "height", -1.0)
    with pytest.raises(ValueError):
        agent.set_dimension(asset, "height", 1.7, provenance="guessed")  # type: ignore[arg-type]

    entry = agent.set_dimension(asset, "height", 1.7, "m", "measured", 0.9, tolerance=0.02)
    assert entry["value"] == 1.7
    assert agent.validate_tolerances(asset, {"height": 1.71}) == []
    defects = agent.validate_tolerances(asset, {"height": 1.9})
    assert len(defects) == 1 and "out of tolerance" in defects[0]


def test_structure_agent_detects_dangling_parents():
    asset = _asset()
    asset.components = [
        AssetComponent(component_id="root"),
        AssetComponent(component_id="arm_l", parent_id="root"),
        AssetComponent(component_id="claw", parent_id="ghost"),
    ]
    result = StructureAgent().run(asset)
    assert result["valid"] is False  # type: ignore[comparison-overlap]
    assert result["dangling_parent_refs"] == ["claw"]


def test_routing_policy():
    assert select_initial_model({}) == "z-image-turbo"
    assert select_initial_model({"requires_lora": True}) == "sdxl-1.0"
    assert select_initial_model({"hero_shot": True}) == "flux-1-schnell"
    assert next_escalation_model("z-image-turbo", 0) == "sdxl-1.0"
    assert next_escalation_model("flux-1-schnell", 0) is None
    assert next_escalation_model("z-image-turbo", 2) is None

    shots = schedule_batch_by_model(
        [{"id": 1, "hero_shot": True}, {"id": 2}, {"id": 3, "requires_controlnet": True}]
    )
    assert [s["id"] for s in shots] == [2, 3, 1]
    assert dynamic_step_budget(3) == 3 * 5 + 6


def test_classify_batch_outcomes_buckets():
    report = classify_batch_outcomes(
        [
            {"run_id": "a", "status": "completed"},
            {"run_id": "b", "status": "escalated"},
            {"run_id": "c", "final_status": "budget_exhausted"},
            {"run_id": "d", "status": "failed"},
            {"run_id": "e"},
        ]
    )
    assert report["total"] == 5
    assert report["counts"] == {
        "completed": 1,
        "failed": 1,
        "escalated": 1,
        "budget_exhausted": 1,
        "incomplete": 1,
    }


async def test_batch_run_and_prune():
    report = await execute_batch_agent_runs(
        "batch_1",
        [
            {
                "run_id": "run_batch_1",
                "project_id": "proj_1",
                "goal": "test",
                "screenplay_text": "INT. LAB - DAY\nAda runs across the lab.\n",
                "default_frame_count": 1,
            }
        ],
    )
    assert report.total_runs == 1
    assert report.completed_runs == 1
    assert report.outcome_counts["completed"] == 1
    assert report.results[0].animatic_ready is True

    store = resolve_persistence_adapter()
    assert await store.get_record("agent_runs", "run_batch_1") is not None

    pruned = await prune_agent_batch_runs("batch_1", ["run_batch_1"])
    assert pruned.pruned_run_ids == ["run_batch_1"]
    assert await store.get_record("agent_runs", "run_batch_1") is None


def test_checkpoints_audit_and_run_control():
    path = save_checkpoint("run_ops", "asset_extraction", {"assets": 3})
    assert Path(path).is_file()
    loaded = load_checkpoint("run_ops", "asset_extraction")
    assert loaded is not None
    assert loaded["payload"] == {"assets": 3}
    assert load_checkpoint("run_ops", "missing_stage") is None
    with pytest.raises(ValueError):
        save_checkpoint("run_ops", "../evil", {})

    record_agent_run_audit("run_ops", {"event": "started"})
    record_agent_run_audit("run_ops", {"event": "finished"}, actor="tester")
    audit = load_agent_run_audit("run_ops")
    assert audit.status == "loaded"
    assert [e["event"] for e in audit.entries] == ["started", "finished"]

    comparison = compare_agent_runs("run_ops", "run_missing")
    assert comparison["status"] == "compared"
    assert comparison["run_a"]["audit_entries_count"] == 2
    assert comparison["deltas"]["step_count_delta"] == 0

    gates = check_all_gates("run_ops")
    assert gates["present"] is False

    run_dir = resolve_contained_path("run_ops")
    assert run_dir.is_dir()
    wiped = reset_run_artifacts("run_ops")
    assert wiped["deleted"] is True
    assert not run_dir.exists()
    assert reset_run_artifacts("run_ops")["deleted"] is False


def test_health_check_shape():
    health = check_agent_health()
    assert health.status in {"ok", "degraded"}
    assert health.persistence_writable is True
    assert "trimesh_procedural" in health.capabilities
    assert health.capabilities["skeleton_stub"]["available"] is False
