from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PIL import Image

# Rule B.9 — Map screenplay camera cues to Master Sheet angle keys
ANGLE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("back", ("rear view", "from behind", "back view", "over the shoulder", "ots", "behind")),
    ("left", ("left profile", "from the left", "left side", "facing left")),
    ("right", ("right profile", "from the right", "right side", "facing right")),
    ("top", ("overhead", "top-down", "top down", "bird's eye", "birds eye", "aerial", "from above")),
    ("bottom", ("from below", "underside", "bottom view", "worm's eye", "low-angle looking up")),
    ("detail", ("close-up", "closeup", "extreme close", "macro", "detail shot", "insert shot")),
    ("q34_fl", ("front-left", "three-quarter left", "3/4 left")),
    ("q34_fr", ("front-right", "three-quarter right", "3/4 right")),
    ("q34_rl", ("rear-left", "back-left")),
    ("q34_rr", ("rear-right", "back-right")),
    ("full_body", ("full body", "full-body", "wide shot", "establishing", "head to toe")),
    ("front", ("front view", "straight on", "facing camera", "head-on")),
]

# Rule B.10 — Safe geometric fallback order (never mirrors left<->right)
ANGLE_FALLBACKS: dict[str, list[str]] = {
    "back": ["q34_rl", "q34_rr", "south", "ground_level", "front"],
    "left": ["q34_fl", "q34_rl", "front"],
    "right": ["q34_fr", "q34_rr", "front"],
    "top": ["aerial", "q34_fl", "front"],
    "bottom": ["low_angle", "front"],
    "q34_fl": ["front", "left"],
    "q34_fr": ["front", "right"],
    "q34_rl": ["back", "left"],
    "q34_rr": ["back", "right"],
    "detail": ["front", "q34_fl"],
    "full_body": ["front", "q34_fl"],
    "front": ["q34_fl", "q34_fr", "north", "ground_level"],
}

ASSET_ID_RE = re.compile(
    r"\b(?:AST_[A-Z0-9_]{2,40}|(?:CHAR|ANIM|PLNT|OBJ|PROP|VEH|BLDG|ROOM|LOC|ENV|MACH|INFRA|ENTI|ENVI)_\d{3})\b",
    re.IGNORECASE,
)


def classify_camera_angle(text: str) -> str:
    low = (text or "").lower()
    for angle, keywords in ANGLE_KEYWORDS:
        if any(k in low for k in keywords):
            return angle
    return "front"


def extract_visible_asset_ids(text: str) -> list[str]:
    seen: list[str] = []
    for match in ASSET_ID_RE.findall(text or ""):
        aid = match.upper()
        if aid not in seen:
            seen.append(aid)
    return seen


def _find_best_angle_png(asset_dir: Path, desired_angle: str) -> tuple[str | None, Path | None, bool]:
    """Returns (selected_angle, path, used_fallback)."""
    if not asset_dir.is_dir():
        return None, None, False

    direct = asset_dir / f"{desired_angle}.png"
    if direct.is_file():
        return desired_angle, direct, False

    for fb in ANGLE_FALLBACKS.get(desired_angle, ["front"]):
        cand = asset_dir / f"{fb}.png"
        if cand.is_file():
            return fb, cand, True

    # Legacy flat PNG fallback
    legacy = sorted([f for f in asset_dir.glob("*.png") if not f.name.startswith("page")], key=lambda x: x.stat().st_mtime, reverse=True)
    if legacy:
        return legacy[0].stem, legacy[0], True

    return None, None, False


def _build_reference_strip(paths: list[Path], out_path: Path, target_w: int = 896, target_h: int = 512) -> Path:
    """Stitch 2+ matched master sheet angles side-by-side into one 896x512 img2img reference."""
    n = len(paths)
    canvas = Image.new("RGB", (target_w, target_h), (245, 245, 245))
    slot_w = max(1, target_w // n)
    for i, p in enumerate(paths):
        with Image.open(p) as im:
            resized = im.convert("RGB").resize((slot_w, target_h), Image.Resampling.LANCZOS)
            canvas.paste(resized, (i * slot_w, 0))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return out_path


def route_master_references(
    run_id: str,
    prompt_text: str,
    shot_id: str,
) -> dict[str, Any]:
    """Select exact angle PNGs (or a composite strip) for all visible assets in a Phase 2 shot."""
    desired_angle = classify_camera_angle(prompt_text)
    asset_ids = extract_visible_asset_ids(prompt_text)
    from previs.services.artifact_store import resolve_contained_path

    assets_root = resolve_contained_path(run_id, "assets")

    matched_angles: dict[str, str] = {}
    matched_paths: list[Path] = []
    reconstruction_notes: list[str] = []

    if assets_root.is_dir():
        for aid in asset_ids:
            chosen_angle, png_path, used_fb = _find_best_angle_png(assets_root / aid, desired_angle)
            if not png_path:
                # Try legacy flat file <assets_root>/<ASSET_ID>_rev*.png
                flat = sorted(assets_root.glob(f"{aid}_rev*.png"), key=lambda x: x.stat().st_mtime, reverse=True)
                if flat:
                    chosen_angle, png_path, used_fb = "legacy_sheet", flat[0], True
            if png_path and chosen_angle:
                matched_angles[aid] = chosen_angle
                matched_paths.append(png_path)
                if used_fb:
                    reconstruction_notes.append(
                        f"Reconstruct {aid} from '{chosen_angle}' reference conservatively; preserve proportions and asymmetrical features."
                    )

        # Fallback if no ID was mentioned in prompt
        if not matched_paths:
            flat_all = sorted(assets_root.glob("*.png"), key=lambda x: x.stat().st_mtime, reverse=True)
            if flat_all:
                matched_angles[flat_all[0].stem.split("_rev")[0]] = "fallback_latest"
                matched_paths.append(flat_all[0])

    ref_path: str | None = None
    if len(matched_paths) == 1:
        ref_path = str(matched_paths[0])
    elif len(matched_paths) >= 2:
        strip_path = resolve_contained_path(run_id, "ref_strips", f"{shot_id}_{desired_angle}.png")
        ref_path = str(_build_reference_strip(matched_paths[:3], strip_path))

    return {
        "desired_angle": desired_angle,
        "visible_asset_ids": asset_ids,
        "matched_angles": matched_angles,
        # Ordered per-asset matches so callers can pick a single init image
        # (previous-frame chaining / location sheet) instead of feeding the
        # composite strip — a collage init destroys scene composition.
        "matched_asset_ids": list(matched_angles.keys()),
        "matched_paths": [str(p) for p in matched_paths],
        "reference_image_path": ref_path,
        "reconstruction_note": " ".join(reconstruction_notes),
    }
