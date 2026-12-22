"""Image-type selection regression tests.

Reported bug: the Studio's image type was always sketch/line drawing —
every other option was ignored. Two root causes:

1. The screenplay parser compiled shot prompts without the selected
   style, baking the sketch preset into ``compiled_prompt`` before the
   renderer ever applied the user's choice (now authoritative-and-
   stripped at render time via ``strip_known_style_positives``).
2. Master-sheet prompt lookup only knew legacy keys
   (``storyboard``/``lineart``/``color_key``), so every canonical UI
   style fell back to the sketch pencil prompt.

The image type is now selected on three axes — color (bw/mono/color),
medium (2d/3d) and finish (sketch/photo/arcane) — resolved to canonical
preset keys, including the Arcane painted style (stylized 3D models
finished with hand-painted 2D brushstrokes).
"""

from __future__ import annotations

import pytest

from previs.agents.asset_bible import _compile_asset_prompt
from previs.agents.image_styles import (
    IMAGE_STYLE_PRESETS,
    apply_image_style,
    axes_for_style_key,
    resolve_image_style_key,
    strip_known_style_positives,
    style_key_for_axes,
)
from previs.agents.master_sheet_templates import build_master_sheet_prompt
from previs.agents.workers import IMAGE_STYLE_PROMPTS, ScreenplayParserWorker
from previs.domain.models.asset import AssetIdentity, UniversalAsset

SCRIPT = """EXT. AGRABAH — ROOFTOPS — CONTINUOUS
Aladdin pulls Jasmine up a ladder and across terracotta roofs.

JASMINE
This is how you live? Running?

They leap a gap; Jasmine lands clean, surprised at herself.
"""


def test_every_axis_combination_resolves_to_a_real_preset():
    for color in ("bw", "mono", "color"):
        for medium in ("2d", "3d", "blend"):
            for finish in ("sketch", "photo", "arcane"):
                key = style_key_for_axes(color, medium, finish)
                assert key in IMAGE_STYLE_PRESETS, (color, medium, finish, key)


def test_canonical_keys_round_trip_through_axes():
    for key in IMAGE_STYLE_PRESETS:
        axes = axes_for_style_key(key)
        assert style_key_for_axes(axes["color"], axes["medium"], axes["finish"]) == key


def test_arcane_alias_and_preset_describe_the_blend():
    assert resolve_image_style_key("arcane") == "arcane_painted"
    positive, _ = apply_image_style("rooftop chase", "arcane")
    assert "hand-painted 2D brushstrokes" in positive
    assert "3D models" in positive
    assert "moving concept art" in positive


def test_strip_known_style_positives():
    styled, _ = apply_image_style("hero shot at dawn", "sketch_line_drawing")
    stripped = strip_known_style_positives(styled)
    assert "hero shot at dawn" in stripped
    assert "black-and-white outline sketch" not in stripped


def test_parser_bakes_selected_style_not_default():
    scenes = ScreenplayParserWorker().parse(SCRIPT, default_frame_count=2, image_style="arcane_painted")
    prompt = scenes[0].shots[0].compiled_prompt
    assert "hand-painted 2D brushstrokes" in prompt
    assert "black-and-white outline sketch" not in prompt


def test_parser_default_remains_sketch():
    scenes = ScreenplayParserWorker().parse(SCRIPT, default_frame_count=1)
    assert "black-and-white outline sketch" in scenes[0].shots[0].compiled_prompt


def test_master_sheet_prompts_respect_canonical_styles():
    asset = UniversalAsset(
        identity=AssetIdentity(
            asset_id="char_jasmine",
            canonical_name="JASMINE",
            domain="biological",
            category="character",
            description="young woman with long black hair",
        )
    )
    assert "photorealistic color cinematography" in _compile_asset_prompt(asset, "photoreal_color")
    assert "hand-painted 2D brushstrokes" in _compile_asset_prompt(asset, "arcane")
    # Canonical keys exist in the shared prompt table (no silent fallback).
    for key in IMAGE_STYLE_PRESETS:
        assert key in IMAGE_STYLE_PROMPTS

    positive, _ = build_master_sheet_prompt(
        asset_name="JASMINE",
        domain="biological",
        category="character",
        description="young woman with long black hair",
        image_style="arcane_painted",
    )
    assert "hand-painted 2D brushstrokes" in positive


@pytest.mark.asyncio
async def test_phase2_run_uses_selected_arcane_style():
    from previs.agents.controller import AgentController

    controller = AgentController(
        run_id="style_arcane_run",
        project_id="proj_style",
        max_steps=30,
        max_budget_usd=2.0,
    )
    result = await controller.run_loop(
        initial_args={
            "screenplay_text": SCRIPT,
            "default_frame_count": 2,
            "image_style": "arcane_painted",
        }
    )
    assert result.final_status == "completed", result.state.status
    frame_outputs = [
        rec.tool_output
        for rec in result.state.history
        if rec.tool_output.get("generated") and rec.tool_output.get("frame_id")
    ]
    assert frame_outputs, "no frames generated"
    for out in frame_outputs:
        prompt = out.get("prompt") or ""
        assert "hand-painted 2D brushstrokes" in prompt, prompt[:300]
        assert "black-and-white outline sketch" not in prompt, prompt[:300]
