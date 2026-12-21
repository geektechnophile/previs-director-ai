from __future__ import annotations

from typing import Any


class GoalPlanner:
    """Decomposes an asset/shot goal into an ordered, auditable execution plan."""

    def create_plan(self, goal: dict[str, Any]) -> list[dict[str, Any]]:
        asset_id = goal["asset_id"]
        dims = goal.get("dims", [1.0, 1.0, 1.0])
        unit = goal.get("unit", "m")
        plan: list[dict[str, Any]] = [
            {
                "step": "classify",
                "tool": "classify_asset",
                "kwargs": {"name": goal["name"], "description": goal.get("description", "")},
            },
            {
                "step": "research_evidence",
                "tool": "verify_and_fuse_evidence",
                "kwargs": {
                    "asset_id": asset_id,
                    "property_name": "length_m",
                    "value": dims[0],
                    "unit": unit,
                    "source_uri": goal.get("source_uri", "https://nasa.gov/spec"),
                },
            },
            {
                "step": "geometry_plan",
                "tool": "plan_geometry_si",
                "kwargs": {
                    "asset_id": asset_id,
                    "target_dims": dims,
                    "unit": unit,
                    "mesh_path": goal.get("mesh_path"),
                },
            },
        ]

        if goal.get("render_prompt") and goal.get("run_id"):
            plan.append({
                "step": "render_shot",
                "tool": "render_shot",
                "kwargs": {
                    "run_id": goal["run_id"],
                    "scene_id": goal.get("scene_id", "SC_01"),
                    "shot_id": goal.get("shot_id", f"{asset_id}_SH01"),
                    "prompt": goal["render_prompt"],
                    "model_name": goal.get("model_name", "sdxl-1.0"),
                    "revision": goal.get("revision", 1),
                    "image_style": goal.get("image_style"),
                },
            })

        if goal.get("check_gates") and goal.get("run_id"):
            plan.append({
                "step": "check_gates",
                "tool": "check_gates",
                "kwargs": {"run_id": goal["run_id"]},
            })

        return plan
