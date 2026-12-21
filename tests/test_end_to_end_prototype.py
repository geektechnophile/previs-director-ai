from __future__ import annotations

import json
from pathlib import Path

import pytest

from previs.agents.controller import AgentController
from previs.agents.export_agent import find_ffmpeg
from previs.services.artifact_store import resolve_contained_path

SCRIPT = """INT. BUNKER - NIGHT
Wide shot of a command bunker. MARA stands by a metal table.

MARA
We move at dawn.

Close-up of the radar console as JONAH enters.

JONAH
The door is locked.
"""


@pytest.mark.asyncio
async def test_placeholder_profile_end_to_end():
    controller = AgentController(run_id="e2e_run_1", project_id="proj_e2e", max_steps=24, max_budget_usd=2.0)
    result = await controller.run_loop(
        initial_args={"screenplay_text": SCRIPT, "default_frame_count": 2, "image_style": "storyboard"}
    )
    assert result.final_status == "completed"
    assert result.state.scenes_count == 1
    assert result.state.frames_count == 2
    assert result.manifest_ready is True
    # Media readiness must match the environment honestly.
    assert result.animatic_media_ready is (find_ffmpeg() is not None)

    run_dir = resolve_contained_path("e2e_run_1")
    manifest = json.loads((run_dir / "animatic_manifest.json").read_text())
    assert manifest["manifest_ready"] is True
    assert manifest["frames_count"] == 2
    bundle_manifest = json.loads((run_dir / "exports" / "bundle_manifest.json").read_text())
    paths = {f["path"] for f in bundle_manifest["files"]}
    assert "animatic_manifest.json" in paths
    assert "asset_bible.json" in paths
    bible = json.loads((run_dir / "asset_bible.json").read_text())
    assert bible["assets"]
    # Draft-stage assets exist; nothing was auto-approved.
    assert all(a["status"] != "approved" for a in bible["assets"])


@pytest.mark.asyncio
async def test_single_step_executes_exactly_one_action():
    controller = AgentController(run_id="e2e_step_1", project_id="proj_step", max_steps=24, max_budget_usd=2.0)
    first = await controller.run_step(
        initial_args={"screenplay_text": SCRIPT, "default_frame_count": 2, "image_style": "storyboard"}
    )
    assert first.steps_executed == 1
    assert first.state.step_count == 1
    assert first.state.scenes_count == 1  # the one action was parsing
    assert first.state.frames_count == 0
    second = await controller.run_step()
    assert second.steps_executed == 1
    assert second.state.step_count == 2
    assert second.state.frames_count == 1  # one frame rendered


def test_demo_script_runs():
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, "scripts/demo.py"],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=Path(__file__).resolve().parent.parent,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "status:" in proc.stdout and "completed" in proc.stdout
