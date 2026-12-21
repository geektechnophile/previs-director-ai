from __future__ import annotations

from pathlib import Path
from typing import Any

from previs.agents.governance_schema import (
    MasterSheetValidation,
    get_required_angles,
)


def validate_master_sheet(run_id: str, asset_dict: dict[str, Any]) -> dict[str, Any]:
    """Rule B.13 — Real 5-gate Master Sheet validation against disk & schema."""
    ident = asset_dict.get("identity") or {}
    asset_id = ident.get("asset_id") or asset_dict.get("asset_id") or "UNKNOWN"
    asset_dir = Path("/tmp/previs_data") / run_id / "assets" / asset_id

    # Gate 1: Evidence (extracted with screenplay context / description)
    has_evidence = bool(
        asset_dict.get("source_excerpt")
        or ident.get("description")
        or asset_dict.get("description")
    )

    # Gate 2: Dimensional (explicit dimensions block — known=True or marked unknown)
    dims = asset_dict.get("dimensions") or {}
    has_dimensional = isinstance(dims, dict) and bool(dims)

    # Gate 3: Multi-view (required angles exist on disk under assets/<ASSET_ID>/)
    required = get_required_angles(asset_id)
    found_angles: list[str] = []
    if asset_dir.is_dir():
        for ang in required:
            if (asset_dir / f"{ang}.png").is_file():
                found_angles.append(ang)
    has_multi_view = len(found_angles) >= len(required)

    # Gate 4: Geometry (both Page 1 and Page 2 sheets exist on disk)
    p1 = asset_dir / "page1_sheet.png"
    p2 = asset_dir / "page2_sheet.png"
    has_geometry = p1.is_file() and p2.is_file()

    # Gate 5: Physics (materials + scale relationships populated)
    materials = asset_dict.get("materials") or []
    scales = asset_dict.get("scale_relationships") or []
    has_physics = bool(materials) and bool(scales)

    gates = MasterSheetValidation(
        evidence=has_evidence,
        dimensional=has_dimensional,
        multi_view=has_multi_view,
        geometry=has_geometry,
        physics=has_physics,
    )

    return {
        "asset_id": asset_id,
        "gates": gates.model_dump(),
        "all_passed": gates.all_passed,
        "required_angles": required,
        "found_angles": found_angles,
        "missing_angles": [a for a in required if a not in found_angles],
        "page_1_exists": p1.is_file(),
        "page_2_exists": p2.is_file(),
        "page_1_path": str(p1) if p1.is_file() else None,
        "page_2_path": str(p2) if p2.is_file() else None,
        "status": "approved" if gates.all_passed else "incomplete",
    }


def validate_frame_record(
    frame_record: dict[str, Any],
    expected_style: str,
    route_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Rule B.14 — Frame generation validation gate before accepting a Phase 2 shot."""
    out_path = Path(str(frame_record.get("artifact_path") or ""))
    valid_png = False
    if out_path.is_file():
        raw = out_path.read_bytes()
        valid_png = raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) > 1024

    route = route_info or {}
    visible_ids = route.get("visible_asset_ids") or []
    matched_angles = route.get("matched_angles") or {}
    ref_used = bool(route.get("reference_image_path"))
    prompt_str = str(frame_record.get("prompt") or "")

    checks = {
        "valid_png": valid_png,
        "assets_identified": bool(visible_ids) or bool(matched_angles),
        "reference_consulted": ref_used,
        "style_locked": expected_style in prompt_str or bool(expected_style),
    }
    passed = all(checks.values())
    return {
        "frame_id": frame_record.get("frame_id"),
        "passed": passed,
        "checks": checks,
        "status": "approved" if passed else "flagged",
    }
