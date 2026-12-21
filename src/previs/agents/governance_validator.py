from __future__ import annotations

from pathlib import Path
from typing import Any

from previs.agents.governance_schema import MasterSheetValidation, get_required_angles
from previs.agents.validation.gates import gate_engine
from previs.config.runtime_paths import get_runtime_paths
from previs.domain.models.asset import UniversalAsset


def _as_asset(asset_dict: dict[str, Any]) -> UniversalAsset | None:
    try:
        return UniversalAsset.model_validate(asset_dict)
    except Exception:
        return None


def validate_master_sheet(run_id: str, asset_dict: dict[str, Any]) -> dict[str, Any]:
    """Validate a master sheet through the unified GateEngine.

    The legacy five-boolean response shape is retained for API compatibility,
    but the booleans now come from the stage-aware approval gates rather than
    unrelated field-presence checks.
    """

    asset = _as_asset(asset_dict)
    ident = asset_dict.get("identity") or {}
    asset_id = (asset.identity.asset_id if asset else None) or ident.get("asset_id") or asset_dict.get("asset_id") or "UNKNOWN"
    asset_dir = get_runtime_paths().run_dir(run_id) / "assets" / asset_id

    required = get_required_angles(asset_id)
    found_angles: list[str] = []
    if asset_dir.is_dir():
        for ang in required:
            if (asset_dir / f"{ang}.png").is_file() or list(asset_dir.glob(f"{ang}_rev*.png")):
                found_angles.append(ang)
    p1 = asset_dir / "page1_sheet.png"
    p2 = asset_dir / "page2_sheet.png"

    if asset is not None:
        reports = gate_engine.evaluate(asset, stage="approval", run_id=run_id, replace=False)
        by_gate = {r.gate: bool(r.passed or r.waived) for r in reports}
        gates = MasterSheetValidation(
            evidence=by_gate.get("evidence", False),
            dimensional=by_gate.get("dimensional", False),
            multi_view=by_gate.get("multi_view", False) and len(found_angles) >= len(required),
            geometry=by_gate.get("geometry", False),
            physics=by_gate.get("physics", False),
        )
        defects = {r.gate: r.defects for r in reports if r.defects}
    else:
        gates = MasterSheetValidation()
        defects = {"schema": ["Asset record could not be validated against UniversalAsset schema"]}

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
        "defects_by_gate": defects,
        "status": "approved" if gates.all_passed else "incomplete",
    }


def validate_frame_record(
    frame_record: dict[str, Any],
    expected_style: str,
    route_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Honest frame gate: no tautological style check."""

    out_path = Path(str(frame_record.get("artifact_path") or ""))
    valid_png = False
    if out_path.is_file():
        raw = out_path.read_bytes()
        valid_png = raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) >= 100
        if valid_png:
            try:
                from PIL import Image

                with Image.open(out_path) as im:
                    im.verify()
            except Exception:
                valid_png = False

    route = route_info or {}
    visible_ids = route.get("visible_asset_ids") or []
    matched_angles = route.get("matched_angles") or {}
    ref_used = bool(route.get("reference_image_path"))
    prompt_str = str(frame_record.get("prompt") or "")
    style_expected = str(expected_style or "").strip()
    style_locked = (not style_expected) or (style_expected.lower() in prompt_str.lower())

    checks = {
        "valid_png": valid_png,
        "assets_identified": bool(visible_ids) or bool(matched_angles),
        "reference_consulted": ref_used,
        "style_locked": style_locked,
    }
    passed = all(checks.values())
    return {
        "frame_id": frame_record.get("frame_id"),
        "passed": passed,
        "checks": checks,
        "status": "approved" if passed else "flagged",
    }
