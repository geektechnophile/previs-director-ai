from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from previs.domain.models.asset import UniversalAsset
from previs.services.artifact_store import resolve_contained_path, validate_safe_id

_QUADRUPED_HINTS = ("animal", "creature", "dog", "horse", "cat", "cow", "deer", "wolf", "quadruped")


def _height_m(asset: UniversalAsset) -> float:
    dims = asset.geometry.dimensions or {}
    raw = dims.get("height_estimate") or dims.get("height")
    if isinstance(raw, dict) and raw.get("value") is not None:
        return max(0.1, float(raw["value"]))
    if isinstance(raw, (int, float)):
        return max(0.1, float(raw))
    return 1.7


def _joint(name: str, parent: str | None, pos: tuple[float, float, float]) -> dict[str, Any]:
    return {"name": name, "parent": parent, "position_m": [round(float(x), 4) for x in pos]}


def _humanoid_skeleton(height_m: float) -> list[dict[str, Any]]:
    h = height_m
    w = h / 1.7  # lateral proportions scale with height
    joints = [
        _joint("pelvis", None, (0, 0, 0.53 * h)),
        _joint("spine", "pelvis", (0, 0, 0.62 * h)),
        _joint("chest", "spine", (0, 0, 0.72 * h)),
        _joint("neck", "chest", (0, 0, 0.82 * h)),
        _joint("head", "neck", (0, 0, 0.92 * h)),
    ]
    for side, sign in (("L", 1), ("R", -1)):
        joints.append(_joint(f"shoulder_{side}", "chest", (sign * 0.20 * w, 0, 0.74 * h)))
        joints.append(_joint(f"elbow_{side}", f"shoulder_{side}", (sign * 0.28 * w, 0, 0.58 * h)))
        joints.append(_joint(f"wrist_{side}", f"elbow_{side}", (sign * 0.30 * w, 0, 0.44 * h)))
        joints.append(_joint(f"hip_{side}", "pelvis", (sign * 0.10 * w, 0, 0.50 * h)))
        joints.append(_joint(f"knee_{side}", f"hip_{side}", (sign * 0.11 * w, 0, 0.28 * h)))
        joints.append(_joint(f"ankle_{side}", f"knee_{side}", (sign * 0.11 * w, 0, 0.05 * h)))
    return joints


def _quadruped_skeleton(height_m: float) -> list[dict[str, Any]]:
    h = height_m
    length = h * 1.6
    joints = [
        _joint("hips", None, (-length / 2, 0, 0.58 * h)),
        _joint("spine", "hips", (0, 0, 0.60 * h)),
        _joint("chest", "spine", (length / 2 - 0.25 * h, 0, 0.58 * h)),
        _joint("neck", "chest", (length / 2, 0, 0.74 * h)),
        _joint("head", "neck", (length / 2 + 0.22 * h, 0, 0.82 * h)),
    ]
    legs = [
        ("front", length / 2 - 0.25 * h),
        ("back", -length / 2 + 0.08 * h),
    ]
    for leg_name, x in legs:
        for side, sign in (("L", 1), ("R", -1)):
            joints.append(_joint(f"{leg_name}_upper_{side}", "chest" if leg_name == "front" else "hips", (x, sign * 0.14 * h, 0.42 * h)))
            joints.append(_joint(f"{leg_name}_lower_{side}", f"{leg_name}_upper_{side}", (x, sign * 0.15 * h, 0.22 * h)))
            joints.append(_joint(f"{leg_name}_paw_{side}", f"{leg_name}_lower_{side}", (x + 0.04 * h, sign * 0.15 * h, 0.03 * h)))
    return joints


def _validate(joints: list[dict[str, Any]]) -> dict[str, Any]:
    names = {j["name"] for j in joints}
    roots = [j["name"] for j in joints if j["parent"] is None]
    dangling = [j["name"] for j in joints if j["parent"] is not None and j["parent"] not in names]
    # Reachability from roots (cycle-safe).
    children: dict[str, list[str]] = {}
    for j in joints:
        if j["parent"]:
            children.setdefault(j["parent"], []).append(j["name"])
    seen: set[str] = set()
    stack = list(roots)
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(children.get(cur, []))
    import math

    by_name = {j["name"]: j for j in joints}
    bone_lengths = []
    for j in joints:
        if j["parent"] and j["parent"] in by_name:
            a, b = by_name[j["parent"]]["position_m"], j["position_m"]
            bone_lengths.append(round(math.dist(a, b), 4))
    return {
        "joint_count": len(joints),
        "roots": roots,
        "dangling_parents": dangling,
        "unreachable_joints": sorted(names - seen),
        "min_bone_length_m": min(bone_lengths) if bone_lengths else None,
        "valid": len(roots) == 1 and not dangling and len(seen) == len(joints),
    }


class RiggingAgent:
    """Procedural skeleton generation for biological assets.

    Produces a validated joint hierarchy ("skeleton_only"): joint trees
    are proportion-scaled from the asset's height estimate and written as
    a JSON artefact when a run_id is available. Skin weights are NOT
    generated — the default geometry is an unskinned proxy mesh, and the
    result says so explicitly. Static (non-biological) assets are marked
    ``not_rigged`` rather than pretending every asset needs a rig.
    """

    def run(self, asset: UniversalAsset, run_id: str | None = None) -> dict[str, object]:
        category = asset.identity.category.lower()
        now = datetime.now(timezone.utc).isoformat()
        if asset.identity.domain != "biological":
            return {
                "stage": "rigging",
                "executed": False,
                "status": "not_rigged",
                "reason": "static/non-biological asset — rigging not applicable",
                "timestamp": now,
            }
        height = _height_m(asset)
        kind = "quadruped" if any(h in category for h in _QUADRUPED_HINTS) else "humanoid"
        joints = _quadruped_skeleton(height) if kind == "quadruped" else _humanoid_skeleton(height)
        validation = _validate(joints)
        skeleton: dict[str, Any] = {
            "asset_id": asset.identity.asset_id,
            "kind": kind,
            "height_m": round(height, 4),
            "joints": joints,
            "validation": validation,
            "skin_weights": "not_generated_requires_skinned_mesh",
            "generator": "procedural_skeleton_v1",
        }
        rig_path: str | None = None
        if run_id:
            validate_safe_id(run_id, "run_id")
            validate_safe_id(asset.identity.asset_id, "asset_id")
            out = resolve_contained_path(run_id, "geometry", f"{asset.identity.asset_id}_rig_rev{asset.revision}.json")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(skeleton, indent=2), encoding="utf-8")
            rig_path = str(out)
        return {
            "stage": "rigging",
            "executed": True,
            "status": "skeleton_only",
            "kind": kind,
            "height_m": round(height, 4),
            "joint_count": validation["joint_count"],
            "validation": validation,
            "skin_weights": skeleton["skin_weights"],
            "rig_path": rig_path,
            "timestamp": now,
        }
