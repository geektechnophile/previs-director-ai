"""Camera routing fixtures (roadmap item 13): structured camera derivation
and master-sheet angle routing accuracy on labelled cue cases.
"""

from __future__ import annotations

from PIL import Image

from previs.agents.camera_angle_router import (
    classify_camera_angle,
    route_master_references,
)
from previs.agents.workers import derive_camera_fields
from previs.services.artifact_store import resolve_contained_path

# (cue, expected framing, expected lens_mm, expected elevation_deg, expected movement)
DERIVE_CASES = [
    ("", "medium", 50.0, 0.0, "static"),
    ("Extreme close-up on the watch", "extreme_close_up", 85.0, 0.0, "static"),
    ("Close-up on her face", "close_up", 85.0, 0.0, "static"),
    ("Establishing shot of the station", "wide", 24.0, 5.0, "static"),
    ("Aerial shot over the harbour", "aerial", 24.0, 65.0, "static"),
    ("Overhead shot of the blueprint", "top_down", 35.0, 85.0, "static"),
    ("Low-angle looking up at the tower", "low_angle", 28.0, -25.0, "static"),
    ("High-angle on the crowd", "high_angle", 35.0, 30.0, "static"),
    ("Over-the-shoulder on Mara", "over_the_shoulder", 50.0, 10.0, "static"),
    ("Insert shot of the letter", "insert", 85.0, 15.0, "static"),
    ("POV through the visor", "pov", 28.0, 0.0, "static"),
    ("Tracking shot alongside the courier", "medium", 50.0, 0.0, "tracking"),
    ("Dolly in on the vault door", "medium", 50.0, 0.0, "dolly_in"),
    ("Crane shot rising over the rooftops", "medium", 50.0, 0.0, "crane"),
]

ANGLE_CASES = [
    ("front view of the courier", "front"),
    ("seen from behind as she walks away", "back"),
    ("left profile against the light", "left"),
    ("right profile in silhouette", "right"),
    ("overhead view of the map room", "top"),
    ("worm's eye from below the grate", "bottom"),
    ("extreme close-up of the dial", "detail"),
    ("three-quarter left view", "q34_fl"),
    ("three-quarter right view", "q34_fr"),
    ("full body wide shot", "full_body"),
    ("an unremarkable moment", "front"),
]


def test_derive_camera_fields_fixtures():
    correct = 0
    for cue, framing, lens, elevation, movement in DERIVE_CASES:
        got = derive_camera_fields(cue, "")
        if (
            got["framing"] == framing
            and got["lens_mm"] == lens
            and got["elevation_deg"] == elevation
            and got["movement"] == movement
        ):
            correct += 1
        else:
            raise AssertionError(f"cue {cue!r}: got {got}, expected framing={framing} lens={lens} elev={elevation} move={movement}")
    assert correct / len(DERIVE_CASES) >= 0.9


def test_classify_camera_angle_fixtures():
    correct = 0
    for text, expected in ANGLE_CASES:
        got = classify_camera_angle(text)
        if got == expected:
            correct += 1
        else:
            raise AssertionError(f"text {text!r}: got {got}, expected {expected}")
    assert correct / len(ANGLE_CASES) >= 0.9


def test_router_selects_exact_angle_not_latest_file():
    run_id = "cam_route_run"
    asset_dir = resolve_contained_path(run_id, "assets", "AST_MARA")
    asset_dir.mkdir(parents=True, exist_ok=True)
    # front.png is NEWER; the cue asks for the back view — router must not
    # fall back to "latest PNG" when an ID-anchored angle match exists.
    import time

    back = asset_dir / "back.png"
    Image.new("RGB", (32, 32), (10, 10, 200)).save(back)
    time.sleep(0.02)
    front = asset_dir / "front.png"
    Image.new("RGB", (32, 32), (200, 10, 10)).save(front)

    result = route_master_references(
        run_id=run_id,
        prompt_text="AST_MARA seen from behind at the vault door, back view",
        shot_id="SH_001",
    )
    assert result["desired_angle"] == "back"
    assert result["matched_angles"] == {"AST_MARA": "back"}
    assert result["reference_image_path"] == str(back)


def test_router_fallback_chain_when_angle_missing():
    run_id = "cam_route_run2"
    asset_dir = resolve_contained_path(run_id, "assets", "AST_DRONE")
    asset_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), (10, 200, 10)).save(asset_dir / "front.png")
    result = route_master_references(
        run_id=run_id,
        prompt_text="AST_DRONE in left profile, from the left",
        shot_id="SH_002",
    )
    assert result["desired_angle"] == "left"
    # left -> q34_fl -> q34_rl -> front (exists): fallback is reported, not silent.
    assert result["matched_angles"] == {"AST_DRONE": "front"}
    assert "Reconstruct AST_DRONE from 'front' reference" in result["reconstruction_note"]
