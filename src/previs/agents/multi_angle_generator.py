from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from previs.agents.governance_schema import get_required_angles, normalize_asset_prefix
from previs.agents.image_styles import DEFAULT_IMAGE_STYLE, LEGACY_ALIASES, apply_image_style
from previs.api.pause_state import wait_if_paused
from previs.model_adapters.registry import resolve_image_adapter

ANGLE_PROMPT_HINTS: dict[str, str] = {
    "front": "strict orthographic front elevation view, centered, neutral straight-on camera",
    "back": "strict orthographic rear back view, centered, straight-on rear camera, no mirroring",
    "left": "strict orthographic left side profile view, facing left, centered, no mirroring",
    "right": "strict orthographic right side profile view, facing right, centered, no mirroring",
    "top": "strict orthographic top-down plan view directly from above, centered",
    "bottom": "strict orthographic underside bottom view directly from below, centered",
    "q34_fl": "front-left three-quarter perspective view, 45-degree angle",
    "q34_fr": "front-right three-quarter perspective view, 45-degree angle",
    "q34_rl": "rear-left three-quarter perspective view, 45-degree angle",
    "q34_rr": "rear-right three-quarter perspective view, 45-degree angle",
    "full_body": "full-body standing view from head to toe, neutral A-pose, centered",
    "detail": "macro close-up detail shot highlighting surface material, texture, and distinctive features",
    "interior": "clean interior cutaway/view showing internal layout and key components",
    "aerial": "high-angle aerial establishing view showing complete footprint and layout",
    "ground_level": "eye-level ground perspective establishing view",
    "wall_north": "straight-on interior elevation view of the north wall",
    "wall_south": "straight-on interior elevation view of the south wall",
    "wall_east": "straight-on interior elevation view of the east wall",
    "wall_west": "straight-on interior elevation view of the west wall",
    "ceiling": "direct upward view of the ceiling structure and fixtures",
    "floor": "direct top-down view of the floor layout and surface",
    "layout": "clean architectural floor-plan layout diagram from above",
    "north": "exterior north-facing elevation/view",
    "south": "exterior south-facing elevation/view",
    "east": "exterior east-facing elevation/view",
    "west": "exterior west-facing elevation/view",
    "end_a": "straight-on view from primary end A",
    "end_b": "straight-on view from opposite end B",
}

PAGE_1_ANGLES = {"front", "back", "left", "right", "top", "bottom", "wall_north", "wall_south", "wall_east", "wall_west", "ceiling", "floor", "north", "south", "east", "west", "end_a", "end_b"}


def _stitch_grid(title: str, angle_paths: list[tuple[str, Path]], out_path: Path, cols: int = 3) -> Path | None:
    valid = [(a, p) for a, p in angle_paths if p.is_file()]
    if not valid:
        return None

    cell_w, cell_h, pad, header_h, label_h = 448, 256, 12, 42, 24
    rows = (len(valid) + cols - 1) // cols
    canvas_w = pad + cols * (cell_w + pad)
    canvas_h = header_h + pad + rows * (cell_h + label_h + pad)

    canvas = Image.new("RGB", (canvas_w, canvas_h), (18, 24, 38))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 12), title, fill=(226, 232, 240))

    for idx, (angle, img_path) in enumerate(valid):
        r, c = divmod(idx, cols)
        x = pad + c * (cell_w + pad)
        y = header_h + pad + r * (cell_h + label_h + pad)
        with Image.open(img_path) as im:
            thumb = im.convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            canvas.paste(thumb, (x, y))
        draw.text((x + 4, y + cell_h + 4), angle.upper(), fill=(148, 163, 184))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return out_path


def generate_dual_master_sheets(
    run_id: str,
    asset_id: str,
    name: str,
    description: str,
    image_style: str | None = None,
    angles_override: list[str] | None = None,
    adapter_override: str | None = None,
) -> dict[str, Any]:
    """Render mandatory angles individually (no mirroring) and stitch Page 1 + Page 2 sheets."""
    resolved_style = LEGACY_ALIASES.get(image_style or "", image_style or DEFAULT_IMAGE_STYLE)
    prefix = normalize_asset_prefix(asset_id)
    angles = angles_override or get_required_angles(prefix)

    from previs.services.artifact_store import resolve_contained_path

    asset_dir = resolve_contained_path(run_id, "assets", asset_id)
    asset_dir.mkdir(parents=True, exist_ok=True)

    adapter = resolve_image_adapter(adapter_override=adapter_override)
    rendered: dict[str, str] = {}
    p1_items: list[tuple[str, Path]] = []
    p2_items: list[tuple[str, Path]] = []

    for angle in angles:
        wait_if_paused(run_id)
        hint = ANGLE_PROMPT_HINTS.get(angle, f"{angle} reference view")
        raw_prompt = f"[{asset_id}] {name} — {description}. Camera: {hint}. Consistent geometry, proportions, and materials."
        pos_prompt, neg_prompt = apply_image_style(raw_prompt, resolved_style)

        out_path = asset_dir / f"{angle}.png"
        kwargs: dict[str, Any] = {
            "out_path": out_path,
            "scene_id": "MASTER",
            "shot_id": asset_id,
            "frame_id": f"{asset_id}_{angle}",
            "prompt": pos_prompt,
            "revision": 1,
        }
        import inspect
        sig = inspect.signature(adapter.render_to_png).parameters
        if "negative_prompt" in sig:
            kwargs["negative_prompt"] = neg_prompt
        if "image_style" in sig:
            kwargs["image_style"] = resolved_style

        adapter.render_to_png(**kwargs)
        if out_path.is_file():
            rendered[angle] = str(out_path)
            if angle in PAGE_1_ANGLES:
                p1_items.append((angle, out_path))
            else:
                p2_items.append((angle, out_path))

    page1_path = _stitch_grid(f"MASTER SHEET PAGE 1 — {asset_id} ({name}) · ORTHOGRAPHIC TURNAROUND", p1_items, asset_dir / "page1_sheet.png")
    page2_path = _stitch_grid(f"MASTER SHEET PAGE 2 — {asset_id} ({name}) · PERSPECTIVE & DETAIL", p2_items, asset_dir / "page2_sheet.png")

    return {
        "asset_id": asset_id,
        "image_style": resolved_style,
        "angles_rendered": rendered,
        "page_1_sheet_path": str(page1_path) if page1_path else None,
        "page_2_sheet_path": str(page2_path) if page2_path else None,
    }
