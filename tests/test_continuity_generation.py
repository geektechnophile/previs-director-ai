"""Cross-frame continuity regression tests.

Reported bug: two consecutive storyboard frames of one scene showed zero
continuity — a character vanished, the architecture mutated, and the
canvas aspect changed. Root causes fixed here:

1. ComfyUI seed was hashed per frame (fresh composition every frame) —
   now scene-stable.
2. Frames were independent txt2img, or img2img from a composite
   character-sheet strip — now frame N+1 chains from frame N's actual
   PNG at moderate denoise, and first frames prefer the environment
   master sheet over the strip.
3. Prompts carried bare asset IDs (no appearance information) — now a
   descriptive environment/character lock plus previous-moment context
   is injected verbatim per frame.
4. img2img output inherited the reference image's canvas — now locked
   with an ImageScale node, and letterbox/border negatives are applied.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from previs.agents.asset_bible import build_descriptive_continuity_lock
from previs.agents.controller import select_frame_reference
from previs.agents.image_styles import apply_image_style
from previs.agents.workers import derive_camera_fields
from previs.domain.models.asset import AssetBible, AssetIdentity, UniversalAsset
from previs.model_adapters.registry import ComfyUIHttpAdapter, comfyui_seed_for


def _asset(asset_id: str, name: str, domain: str, category: str, description: str) -> UniversalAsset:
    return UniversalAsset(
        identity=AssetIdentity(
            asset_id=asset_id,
            canonical_name=name,
            domain=domain,
            category=category,
            description=description,
        )
    )


def _bible() -> AssetBible:
    return AssetBible(
        run_id="run_continuity",
        project_id="proj_continuity",
        phase_status="awaiting_asset_approval",
        assets=[
            _asset(
                "char_jasmine",
                "JASMINE",
                "biological",
                "character",
                "young woman with long black hair, teal silk outfit with gold trim",
            ),
            _asset(
                "char_aladdin",
                "ALADDIN",
                "biological",
                "character",
                "young man, tousled black hair, street-rat vest and trousers",
            ),
            _asset(
                "loc_agrabah_rooftops",
                "AGRABAH ROOFTOPS",
                "environmental",
                "location",
                "terracotta tiled flat rooftops, sandstone houses, minarets, desert city",
            ),
        ],
    )


def test_descriptive_lock_has_environment_and_character_text():
    lock = build_descriptive_continuity_lock(
        "run_continuity",
        ["loc_agrabah_rooftops", "char_jasmine", "char_aladdin"],
        heading="EXT. AGRABAH — ROOFTOPS — CONTINUOUS",
        bible=_bible(),
    )
    assert "Environment lock" in lock
    assert "EXT. AGRABAH — ROOFTOPS — CONTINUOUS" in lock
    assert "terracotta tiled flat rooftops" in lock
    assert "Character/prop continuity lock" in lock
    assert "teal silk outfit with gold trim" in lock
    assert "street-rat vest" in lock
    # IDs alone carry no visual information and must not be the lock text.
    assert "char_jasmine" not in lock


def test_descriptive_lock_empty_for_unknown_run_and_ids():
    assert build_descriptive_continuity_lock("run_missing", ["char_jasmine"]) == ""
    assert build_descriptive_continuity_lock("run_continuity", ["nope"], bible=_bible()) == ""


def _png(path: Path) -> Path:
    Image.new("RGB", (64, 36), (200, 180, 160)).save(path)
    return path


def test_select_reference_chains_previous_frame(tmp_path):
    prev_png = _png(tmp_path / "FRM_001_rev1.png")
    frames = [
        {
            "frame_id": "FRM_001",
            "shot_id": "SH_001",
            "artifact_path": str(prev_png),
        }
    ]
    planned = [{"shot_id": "SH_001"}, {"shot_id": "SH_002"}]
    sel = select_frame_reference(
        frames=frames,
        planned_shots=planned,
        shot_id="SH_002",
        frame_id="FRM_002",
        route_info={"reference_image_path": "/some/strip.png", "matched_paths": [], "matched_asset_ids": []},
        asset_domains={},
    )
    assert sel["reference_source"] == "previous_frame"
    assert sel["previous_frame_id"] == "FRM_001"
    assert sel["reference_image_path"] == str(prev_png)
    assert sel["denoise"] == 0.5


def test_select_reference_prefers_environment_master(tmp_path):
    char_png = _png(tmp_path / "char_front.png")
    env_png = _png(tmp_path / "loc_aerial.png")
    sel = select_frame_reference(
        frames=[],
        planned_shots=[{"shot_id": "SH_001"}],
        shot_id="SH_001",
        frame_id="FRM_001",
        route_info={
            "reference_image_path": "/some/strip.png",
            "matched_paths": [str(char_png), str(env_png)],
            "matched_asset_ids": ["char_jasmine", "loc_agrabah_rooftops"],
        },
        asset_domains={"char_jasmine": "biological", "loc_agrabah_rooftops": "environmental"},
    )
    assert sel["reference_source"] == "master_sheet"
    assert sel["reference_image_path"] == str(env_png)
    assert sel["denoise"] == 0.6


def test_select_reference_strip_fallback_without_environment(tmp_path):
    a = _png(tmp_path / "a.png")
    b = _png(tmp_path / "b.png")
    sel = select_frame_reference(
        frames=[],
        planned_shots=[{"shot_id": "SH_001"}],
        shot_id="SH_001",
        frame_id="FRM_001",
        route_info={
            "reference_image_path": "/runs/x/ref_strips/SH_001_front.png",
            "matched_paths": [str(a), str(b)],
            "matched_asset_ids": ["char_aladdin", "char_jasmine"],
        },
        asset_domains={"char_aladdin": "biological", "char_jasmine": "biological"},
    )
    assert sel["reference_source"] == "master_strip"
    assert sel["reference_image_path"].endswith("SH_001_front.png")


def test_seed_is_scene_stable():
    assert comfyui_seed_for("SC_001", 1) == comfyui_seed_for("SC_001", 1)
    assert comfyui_seed_for("SC_001", 2) == comfyui_seed_for("SC_001", 1) + 1000
    assert comfyui_seed_for("SC_001", 1) != comfyui_seed_for("SC_002", 1)


def test_continuity_negatives_present():
    _, negative = apply_image_style("rooftop chase", "sketch_line_drawing")
    assert "letterbox bars" in negative
    assert "missing main characters" in negative
    assert "inconsistent architecture" in negative


def test_action_camera_cues_widen_framing():
    leap = derive_camera_fields("", "They leap a gap between rooftops")
    assert leap["framing"] == "wide"
    assert leap["lens_mm"] == 35.0
    # Explicit framing cues still win over action defaults.
    close = derive_camera_fields("extreme close-up", "she leaps back")
    assert close["framing"] == "extreme_close_up"


def test_flux_img2img_locks_canvas_and_seed(tmp_path):
    from test_comfyui_phase2_e2e import _MockComfy

    ref = _png(tmp_path / "ref.png")
    with _MockComfy() as mock:
        adapter = ComfyUIHttpAdapter(base_url=mock.base_url)
        adapter.render_to_png(
            out_path=tmp_path / "f1.png",
            scene_id="SC_001",
            shot_id="SH_001",
            frame_id="FRM_001",
            prompt="Jasmine on rooftops",
            revision=1,
            model_name="flux-1-schnell",
            reference_image_path=str(ref),
            denoise=0.5,
        )
        wf1 = mock.prompts[-1]["prompt"]
        adapter.render_to_png(
            out_path=tmp_path / "f2.png",
            scene_id="SC_001",
            shot_id="SH_002",
            frame_id="FRM_002",
            prompt="Jasmine leaps the gap",
            revision=1,
            model_name="flux-1-schnell",
            reference_image_path=str(ref),
            denoise=0.5,
        )
        wf2 = mock.prompts[-1]["prompt"]

    # Canvas locked to the EmptyLatent size via ImageScale (node 14).
    assert wf1["14"]["class_type"] == "ImageScale"
    assert wf1["14"]["inputs"]["width"] == wf1["5"]["inputs"]["width"]
    assert wf1["14"]["inputs"]["height"] == wf1["5"]["inputs"]["height"]
    assert wf1["14"]["inputs"]["image"] == ["12", 0]
    assert wf1["13"]["inputs"]["pixels"] == ["14", 0]
    assert wf1["13"]["inputs"]["vae"] == ["11", 0]
    # Same scene + revision => identical seed across frames.
    assert wf1["3"]["inputs"]["seed"] == wf2["3"]["inputs"]["seed"]
    assert wf1["3"]["inputs"]["seed"] == comfyui_seed_for("SC_001", 1)


@pytest.mark.asyncio
async def test_phase2_second_frame_chains_from_first():
    """End-to-end (placeholder profile): FRM_002 must reference FRM_001 and
    its prompt must carry the descriptive lock + previous-moment context."""
    from previs.agents.controller import AgentController

    script = "\n".join(
        [
            "EXT. AGRABAH — ROOFTOPS — CONTINUOUS",
            "Aladdin pulls Jasmine up a ladder and across terracotta roofs.",
            "GUARDS pour into the street below.",
            "",
            "JASMINE",
            "This is how you live? Running?",
            "",
            "ALADDIN",
            "It's how I survive. There's a difference.",
            "",
            "They leap a gap; Jasmine lands clean, surprised at herself.",
        ]
    )
    controller = AgentController(
        run_id="continuity_e2e",
        project_id="proj_continuity",
        max_steps=30,
        max_budget_usd=2.0,
    )
    result = await controller.run_loop(
        initial_args={"screenplay_text": script, "default_frame_count": 2, "image_style": "sketch_line_drawing"}
    )
    assert result.final_status == "completed", result.state.status

    frame_outputs = [
        rec.tool_output
        for rec in result.state.history
        if rec.tool_output.get("generated") and rec.tool_output.get("frame_id")
    ]
    by_frame = {o["frame_id"]: o for o in frame_outputs}
    assert "FRM_001" in by_frame and "FRM_002" in by_frame, by_frame.keys()

    route2 = by_frame["FRM_002"].get("camera_route") or {}
    assert route2.get("reference_source") == "previous_frame", route2
    assert route2.get("previous_frame_id") == "FRM_001"

    prompt2 = by_frame["FRM_002"].get("prompt") or ""
    assert "Environment lock" in prompt2
    assert "AGRABAH" in prompt2
    assert "Previous moment in the same scene" in prompt2
    assert "Continue the same scene from the previous frame" in prompt2
