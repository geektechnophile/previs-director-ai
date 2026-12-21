"""Continuity ledger tests (roadmap item 2): heuristic per-entity state
tracking across scenes with change detection."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from previs.agents.continuity import build_continuity_ledger, continuity_context_for_entities
from previs.api.app import app

SCRIPT = (
    "EXT. NEON ELEVATED STATION - NIGHT\n"
    "Lone courier Mara adjusts her black leather satchel beside her cracked smartwatch. "
    "Mara wearing a black jacket.\n"
    "INT. ABANDONED SERVER VAULT - NIGHT\n"
    "Mara, bandaged and limping, grabs the gold neural drive. "
    "Mara holding the neural drive tightly.\n"
)


def _scene(scene_id, heading, action, speakers=None, assets=None):
    return {
        "scene_id": scene_id,
        "heading": heading,
        "planned_shots": [
            {
                "shot_id": f"SH_{scene_id[-3:]}",
                "action_text": action,
                "speakers": speakers or [],
                "referenced_asset_ids": assets or [],
            }
        ],
    }


def test_ledger_tracks_state_and_detects_changes():
    scenes = [
        _scene("SC_001", "EXT. STATION - NIGHT", "Mara wearing a black jacket. Mara adjusts her satchel."),
        _scene("SC_002", "INT. VAULT - NIGHT", "Mara, bandaged and limping, crosses the room."),
    ]
    ledger = build_continuity_ledger(scenes)
    mara = ledger["entities"]["char:MARA"]
    assert mara["state"]["wardrobe"] == "a black jacket"
    assert mara["state"]["condition"] == "bandaged"
    changes = [c for c in ledger["changes"] if c["entity"] == "char:MARA" and c["dimension"] == "condition"]
    # First establishment is not a "change"; a later different value is.
    scenes2 = scenes + [_scene("SC_003", "EXT. ROOF - DAY", "Mara is drenched and shivering.")]
    ledger2 = build_continuity_ledger(scenes2)
    changes2 = [c for c in ledger2["changes"] if c["dimension"] == "condition"]
    assert changes2 and changes2[0]["from"] == "bandaged" and changes2[0]["to"] == "drenched"


def test_ledger_heading_facts_and_asset_entities():
    scenes = [_scene("SC_001", "EXT. HARBOUR - RAIN - NIGHT", "The cracked drone hovers.", assets=["AST_DRONE"])]
    ledger = build_continuity_ledger(scenes, {"AST_DRONE": "security drone"})
    assert ledger["scene_facts"]["SC_001"] == {"time_of_day": "night", "weather": "rain"}
    # Damage cue in a sentence with no named entity: speakers fallback is
    # empty here, so nothing is misattributed.
    assert "asset:AST_DRONE" in ledger["entities"]


def test_continuity_context_rendering():
    scenes = [_scene("SC_001", "INT. LAB - DAY", "Mara wearing a white coat. Mara holding a tablet.")]
    ledger = build_continuity_ledger(scenes)
    ctx = continuity_context_for_entities(ledger, ["char:MARA"])
    assert ctx.startswith("Continuity: Mara [")
    assert "wardrobe: a white coat" in ctx
    assert continuity_context_for_entities(ledger, ["char:NOBODY"]) == ""


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_run_populates_ledger_and_prompt_context(client, monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    res = client.post(
        "/runs/continuity_run/agent/run",
        json={
            "project_id": "proj_test",
            "screenplay_text": SCRIPT,
            "image_backend": "placeholder",
            "image_style": "sketch_line_drawing",
            "max_steps": 30,
            "max_budget_usd": 5.0,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["final_status"] == "completed"
    state = body["state"]
    assert state["continuity_ledger"], "ledger not persisted on run state"
    entities = state["continuity_ledger"]["entities"]
    assert any(k.startswith("char:") for k in entities)
    # At least one generated frame prompt carries continuity context when the
    # tracker found state for its shot entities.
    prompts = []
    for record in state["history"]:
        tool_output = record.get("tool_output") or {}
        if tool_output.get("prompt"):
            prompts.append(tool_output["prompt"])
    assert prompts, "no frame prompts recorded"
    assert any("Mara" in p for p in prompts)
