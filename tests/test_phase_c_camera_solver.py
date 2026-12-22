"""Phase C: set-layout camera solver (Prototype Value roadmap).

The solver places cameras in a 2D room plan derived from location
dimensions (or labelled defaults), keeps every shot of a scene on one
side of the axis (180-degree rule), clamps cameras inside the room and
widens the lens when a wide shot cannot fit.
"""

from __future__ import annotations

import pytest

from previs.agents.set_layout_solver import solve_scene_layout
from previs.services.capabilities import build_capability_report


def _shot(shot_id: str, framing: str = "medium", **kw):
    base = {
        "shot_id": shot_id,
        "framing": framing,
        "lens_mm": kw.get("lens_mm", 50.0),
        "camera_height_m": 1.6,
        "azimuth_deg": 0.0,
        "elevation_deg": 0.0,
        "axis_id": "AXIS_1",
        "axis_deg": 0.0,
        "screen_direction": "left_to_right",
    }
    base.update(kw)
    return base


def test_solver_places_medium_shot_inside_room():
    layout = solve_scene_layout(
        scene_id="SC_001",
        heading="INT. OFFICE - DAY",
        location_dims_m=(10.0, 8.0),
        planned_shots=[_shot("SH_001")],
    )
    shot = layout["shots"][0]
    assert shot["camera_pos_m"][0] == pytest.approx(0.0, abs=0.01)
    assert shot["camera_pos_m"][1] == pytest.approx(-2.8, abs=0.05)  # side_sign -1 * normal
    assert shot["distance_m"] == pytest.approx(2.8, abs=0.05)
    assert layout["room"]["source"] == "asset_dimensions"
    assert layout["axis"]["camera_side_sign"] == -1


def test_solver_keeps_single_camera_side_across_shots():
    layout = solve_scene_layout(
        scene_id="SC_001",
        heading="INT. OFFICE - DAY",
        location_dims_m=(12.0, 9.0),
        planned_shots=[
            _shot("SH_001", "medium"),
            _shot("SH_002", "close_up", screen_direction="right_to_left"),
            _shot("SH_003", "wide", lens_mm=24.0),
        ],
    )
    signs = {s["side_sign"] for s in layout["shots"]}
    assert signs == {-1}  # first shot's direction wins for the whole scene
    ys = [s["camera_pos_m"][1] for s in layout["shots"]]
    assert all(y < 0 for y in ys)  # never crosses the axis


def test_solver_widens_lens_when_wide_shot_cannot_fit():
    layout = solve_scene_layout(
        scene_id="SC_001",
        heading="INT. SMALL ROOM - DAY",
        location_dims_m=(6.0, 5.0),
        planned_shots=[_shot("SH_001", "wide", lens_mm=24.0)],
    )
    shot = layout["shots"][0]
    # Desired 6.5m distance in a 5m-deep room: clamped to the wall.
    assert abs(shot["camera_pos_m"][1]) <= 2.5 + 1e-9
    assert shot["lens_widened_to_fit_room"] is True
    assert shot["lens_mm"] < 24.0
    assert shot["notes"]


def test_solver_exterior_uses_open_area_without_clamping():
    layout = solve_scene_layout(
        scene_id="SC_009",
        heading="EXT. AGRABAH ROOFTOPS - CONTINUOUS",
        location_dims_m=None,
        planned_shots=[_shot("SH_001", "wide", lens_mm=24.0)],
    )
    shot = layout["shots"][0]
    assert layout["room"]["source"].startswith("default_assumption_exterior")
    assert shot["distance_m"] == pytest.approx(6.5, abs=0.05)
    assert shot["lens_widened_to_fit_room"] is False


def test_solver_rotates_with_axis_degrees():
    layout = solve_scene_layout(
        scene_id="SC_002",
        heading="INT. HALL - DAY",
        location_dims_m=(14.0, 14.0),
        planned_shots=[_shot("SH_001", "medium", axis_deg=90.0)],
    )
    shot = layout["shots"][0]
    # Axis rotated 90deg: normal points along -x; camera on -side => +x.
    assert shot["camera_pos_m"][0] == pytest.approx(2.8, abs=0.05)
    assert abs(shot["camera_pos_m"][1]) < 0.05


def test_camera_planning_capability_implemented():
    report = build_capability_report()
    status = {c["id"]: c["status"] for c in report["capabilities"]}["camera_planning"]
    assert status == "implemented"


@pytest.mark.asyncio
async def test_phase2_frames_carry_solved_camera_positions():
    from previs.agents.controller import AgentController

    script = (
        "INT. SMALL OFFICE - DAY\n"
        "Wide shot of MARA crossing the cramped office with a folder.\n\n"
        "MARA\nWe ship at dawn.\n\n"
        "JONAH enters with coffee.\n"
    )
    controller = AgentController(
        run_id="solver_e2e", project_id="proj_solver", max_steps=30, max_budget_usd=2.0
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
    assert frame_outputs
    for out in frame_outputs:
        cam = out.get("camera") or {}
        assert cam.get("camera_pos_m"), f"solved camera position missing in {out.get('frame_id')}: {cam}"
