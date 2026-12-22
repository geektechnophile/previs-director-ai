"""2D top-down set-layout camera solver.

Given a scene heading, optional location dimensions and the planned
shots (framing/screen-direction intent from the deterministic parser),
solve a camera position per shot in a top-down room plan:

- the room is a rectangle of the location asset's dimensions, or a
  labelled assumption (12x9 m interior / 40x40 m exterior open area);
- every shot in the scene is solved from the SAME side of the scene
  axis (the 180-degree rule), derived from the first shot's
  screen direction;
- subject distance follows framing (close-up < medium < wide), and the
  camera is clamped inside the room — if a wide shot cannot fit, the
  lens is widened (with a note) instead of placing the camera in a wall.

Assumptions are recorded in the output (subject at room centre, no
occlusion raycasting against props), so the layout is an honest
planning artefact rather than a claimed physical set survey.
"""

from __future__ import annotations

import math
import re
from typing import Any

SOLVER_ID = "set_layout_solver_v1"

# Horizontal subject->camera distance per framing (metres).
_FRAMING_DISTANCE_M: dict[str, float] = {
    "extreme_close_up": 0.9,
    "close_up": 1.3,
    "insert": 0.8,
    "pov": 0.3,
    "over_the_shoulder": 1.7,
    "medium": 2.8,
    "wide": 6.5,
    "extreme_wide": 10.0,
    "aerial": 0.1,
    "top_down": 0.1,
}

_DEFAULT_LENS_MM: dict[str, float] = {
    "extreme_close_up": 85.0,
    "close_up": 85.0,
    "insert": 85.0,
    "pov": 28.0,
    "over_the_shoulder": 50.0,
    "medium": 50.0,
    "wide": 24.0,
    "extreme_wide": 20.0,
    "aerial": 24.0,
    "top_down": 35.0,
}


def _is_interior(heading: str) -> bool:
    return bool(re.match(r"\s*(INT\.|I/E\.)", heading or "", re.IGNORECASE))


def solve_scene_layout(
    *,
    scene_id: str,
    heading: str,
    location_dims_m: tuple[float, float] | None,
    planned_shots: list[dict[str, Any]],
) -> dict[str, Any]:
    """Solve camera positions for one scene's planned shots."""
    interior = _is_interior(heading)
    if location_dims_m:
        room_w, room_d = float(location_dims_m[0]), float(location_dims_m[1])
        room_source = "asset_dimensions"
    elif interior:
        room_w, room_d = 12.0, 9.0
        room_source = "default_assumption_interior_12x9"
    else:
        room_w, room_d = 40.0, 40.0
        room_source = "default_assumption_exterior_open_area_40x40"

    shots = list(planned_shots or [])
    first = shots[0] if shots else {}
    axis_deg = float(first.get("axis_deg") or 0.0)
    axis_id = str(first.get("axis_id") or "AXIS_1")
    # One camera side for the whole scene (180-degree rule): the side is
    # taken from the first shot's screen direction and never crossed.
    side_sign = -1.0 if str(first.get("screen_direction") or "left_to_right") == "left_to_right" else 1.0

    theta = math.radians(axis_deg)
    # Axis unit vector and its left-hand normal.
    ax, ay = math.cos(theta), math.sin(theta)
    nx, ny = -math.sin(theta), math.cos(theta)

    solved: list[dict[str, Any]] = []
    notes: list[str] = []
    for shot in shots:
        framing = str(shot.get("framing") or "medium")
        desired = _FRAMING_DISTANCE_M.get(framing, 2.8)
        lens = float(shot.get("lens_mm") or _DEFAULT_LENS_MM.get(framing, 50.0))
        azimuth = float(shot.get("azimuth_deg") or (35.0 if framing == "over_the_shoulder" else 0.0))
        height = float(shot.get("camera_height_m") or 1.6)
        elevation = float(shot.get("elevation_deg") or 0.0)

        # Camera offset direction: axis normal rotated by azimuth, on the
        # scene's single camera side.
        phi = math.radians(azimuth)
        dx = nx * math.cos(phi) - ny * math.sin(phi)
        dy = nx * math.sin(phi) + ny * math.cos(phi)
        if framing == "pov":
            # POV: camera sits at the subject, looking along the axis.
            dx, dy = ax, ay
            desired = 0.3
        cx = side_sign * dx * desired
        cy = side_sign * dy * desired

        # Clamp inside the room; widen the lens if the shot cannot fit.
        clamped_x = max(-room_w / 2.0, min(room_w / 2.0, cx))
        clamped_y = max(-room_d / 2.0, min(room_d / 2.0, cy))
        actual = math.hypot(clamped_x, clamped_y)
        shot_notes: list[str] = []
        lens_widened = False
        if desired > 0 and actual < desired * 0.75 and framing not in ("aerial", "top_down", "pov"):
            ratio = max(0.35, actual / desired) if desired else 1.0
            lens = round(max(14.0, lens * ratio), 1)
            lens_widened = True
            shot_notes.append("lens widened to fit room: wide shot distance clamped to room bounds")
        if (clamped_x, clamped_y) != (cx, cy):
            shot_notes.append("camera clamped inside room bounds")

        solved.append(
            {
                "shot_id": str(shot.get("shot_id") or ""),
                "framing": framing,
                "subject_pos_m": [0.0, 0.0],
                "camera_pos_m": [round(clamped_x, 3), round(clamped_y, 3), round(height, 3)],
                "distance_m": round(actual, 3),
                "desired_distance_m": desired,
                "lens_mm": lens,
                "azimuth_deg": azimuth,
                "elevation_deg": elevation,
                "camera_height_m": height,
                "axis_id": axis_id,
                "axis_deg": axis_deg,
                "side_sign": int(side_sign),
                "lens_widened_to_fit_room": lens_widened,
                "notes": shot_notes,
            }
        )
        notes.extend(shot_notes)

    return {
        "scene_id": scene_id,
        "heading": heading,
        "solver": SOLVER_ID,
        "room": {"width_m": room_w, "depth_m": room_d, "source": room_source},
        "axis": {"id": axis_id, "deg": axis_deg, "camera_side_sign": int(side_sign)},
        "assumptions": [
            "subject placed at room centre for all shots",
            "no occlusion raycasting against props or furniture",
            "exterior scenes use an open-area plan (no walls to clamp against)",
        ],
        "notes": sorted(set(notes)),
        "shots": solved,
    }
