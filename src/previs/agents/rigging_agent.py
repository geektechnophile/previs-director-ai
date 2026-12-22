from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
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


def _point_segment_distance(p, a, b) -> float:
    import math

    ax, ay, az = a
    bx, by, bz = b
    px, py, pz = p
    abx, aby, abz = bx - ax, by - ay, bz - az
    denom = abx * abx + aby * aby + abz * abz
    if denom <= 0:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby + (pz - az) * abz) / denom))
    proj = (ax + t * abx, ay + t * aby, az + t * abz)
    return math.dist(p, proj)


def compute_skin_weights(vertices, joints: list[dict[str, Any]], max_influences: int = 4) -> dict[str, Any]:
    """Distance-based skin weights over bone segments (top-4 influences).

    Each non-root joint defines a bone segment (parent -> joint); the root
    joint is a point bone. Vertex weights use inverse-distance-squared
    falloff to the bone segments, normalised to sum to 1. Deterministic
    and dependency-light (no geodesic solver); within a rigid limb segment
    this is exact, across joints it is a smooth blend by design.
    """
    by_name = {j["name"]: j for j in joints}
    bones: list[tuple[int, tuple, tuple]] = []
    bone_names: list[str] = []
    for idx, joint in enumerate(joints):
        pos = tuple(joint["position_m"])
        parent = by_name.get(joint["parent"]) if joint.get("parent") else None
        a = tuple(parent["position_m"]) if parent else pos
        bones.append((idx, a, pos))
        bone_names.append(joint["name"])
    weights: list[list[list[float]]] = []
    for vertex in vertices:
        scored: list[tuple[float, int]] = []
        for idx, a, b in bones:
            d = _point_segment_distance(tuple(vertex), a, b)
            scored.append((1.0 / (d * d + 1e-6), idx))
        scored.sort(reverse=True)
        top = scored[:max_influences]
        total = sum(w for w, _ in top) or 1.0
        weights.append([[idx, round(w / total, 4)] for w, idx in top])
    return {
        "method": "inverse_distance_squared_to_bone_segments_top4",
        "bone_names": bone_names,
        "vertex_count": len(weights),
        "weights": weights,
    }


class RiggingAgent:
    """Procedural skeleton generation for biological assets.

    Produces a validated joint hierarchy, proportion-scaled from the
    asset's height estimate, written as a JSON artefact when a run_id is
    available. When the asset has a mesh artefact, skin weights are
    generated onto it (inverse-distance-to-bone-segments, top-4
    influences, mesh normalised into the skeleton frame) and the status
    is "skinned"; without a mesh the result stays honestly
    "skeleton_only". Static (non-biological) assets are marked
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
            "generator": "procedural_skeleton_v2",
        }
        rig_status = "skeleton_only"
        mesh_uri = asset.geometry.mesh_uri
        if mesh_uri and Path(mesh_uri).is_file():
            try:
                import trimesh

                mesh = trimesh.load(str(mesh_uri), force="mesh")
                raw_vertices = [
                    [float(x) for x in v] for v in getattr(mesh, "vertices", [])
                ]
                if raw_vertices:
                    min_z = min(v[2] for v in raw_vertices)
                    max_z = max(v[2] for v in raw_vertices)
                    cx = (min(v[0] for v in raw_vertices) + max(v[0] for v in raw_vertices)) / 2.0
                    cy = (min(v[1] for v in raw_vertices) + max(v[1] for v in raw_vertices)) / 2.0
                    span_z = max(1e-6, max_z - min_z)
                    scale = height / span_z
                    normalized = [
                        [(v[0] - cx) * scale, (v[1] - cy) * scale, (v[2] - min_z) * scale]
                        for v in raw_vertices
                    ]
                    # Bound artefact size on very dense meshes (stride-sampled,
                    # recorded honestly in the artefact).
                    stride = max(1, len(normalized) // 20000 + 1)
                    sampled = normalized[::stride]
                    skin = compute_skin_weights(sampled, joints)
                    skeleton["skin_weights"] = {
                        **skin,
                        "vertex_stride": stride,
                        "source_mesh_vertex_count": len(normalized),
                        "frame_normalization": "bbox_xy_centered_grounded_z_uniform_scale_to_skeleton_height",
                    }
                    rig_status = "skinned"
            except Exception:
                rig_status = "skeleton_only"
        rig_path: str | None = None
        if run_id:
            validate_safe_id(run_id, "run_id")
            validate_safe_id(asset.identity.asset_id, "asset_id")
            out = resolve_contained_path(run_id, "geometry", f"{asset.identity.asset_id}_rig_rev{asset.revision}.json")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(skeleton, indent=2), encoding="utf-8")
            rig_path = str(out)
        skin_summary = skeleton["skin_weights"]
        if isinstance(skin_summary, dict):
            skin_summary = {
                "method": skin_summary["method"],
                "bone_count": len(skin_summary["bone_names"]),
                "vertex_count": skin_summary["vertex_count"],
                "source_mesh_vertex_count": skin_summary["source_mesh_vertex_count"],
            }
        return {
            "stage": "rigging",
            "executed": True,
            "status": rig_status,
            "kind": kind,
            "height_m": round(height, 4),
            "joint_count": validation["joint_count"],
            "validation": validation,
            "skin_weights": skin_summary,
            "rig_path": rig_path,
            "timestamp": now,
        }
