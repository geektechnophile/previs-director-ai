from __future__ import annotations

from typing import Any, Callable

from previs.agents.geometry.geometry_orchestrator import GeometryOrchestrator
from previs.agents.image_styles import apply_image_style
from previs.agents.measurements.units import to_meters
from previs.agents.perception.asset_classification_agent import AssetClassificationAgent
from previs.agents.reference.evidence_fusion_agent import EvidenceFusionAgent
from previs.agents.reference.source_verification_agent import SourceVerificationAgent
from previs.agents.run_control import check_all_gates
from previs.model_adapters.registry import ComfyUIHttpAdapter
from previs.services.artifact_store import resolve_contained_path


class ToolRegistry:
    """Single structured interface exposing previs-mvp capabilities as typed tools."""

    def __init__(self) -> None:
        self._classifier = AssetClassificationAgent()
        self._verifier = SourceVerificationAgent()
        self._fusion = EvidenceFusionAgent()
        self._geo = GeometryOrchestrator()
        self._comfy = ComfyUIHttpAdapter()
        self._tools: dict[str, Callable[..., dict[str, Any]]] = {
            "classify_asset": self._classify_asset,
            "verify_and_fuse_evidence": self._verify_and_fuse,
            "plan_geometry_si": self._plan_geometry_si,
            "render_shot": self._render_shot,
            "check_gates": self._check_gates,
        }

    def list_tools(self) -> list[str]:
        return sorted(self._tools.keys())

    def call(self, tool_name: str, **kwargs: Any) -> dict[str, Any]:
        if tool_name not in self._tools:
            return {"ok": False, "error": f"unknown_tool: {tool_name}"}
        try:
            data = self._tools[tool_name](**kwargs)
            return {"ok": True, "tool": tool_name, "data": data}
        except Exception as exc:
            return {"ok": False, "tool": tool_name, "error": str(exc)}

    def _classify_asset(self, name: str, description: str = "") -> dict[str, Any]:
        return self._classifier.classify(name=name, description=description)

    def _verify_and_fuse(
        self,
        asset_id: str,
        property_name: str,
        value: float,
        unit: str,
        source_uri: str,
        source_type: str = "manufacturer_datasheet",
    ) -> dict[str, Any]:
        verified = self._verifier.score_source(source_uri, source_type)
        si_val = to_meters(value, unit) if unit in {"mm", "cm", "m", "in", "ft"} else value
        fused = self._fusion.fuse(
            asset_id,
            {property_name: [{"value": si_val, "uri": verified["uri"], "reliability_score": verified["reliability_score"]}]},
        )
        return {"verified_source": verified, "si_value": si_val, "fused": fused}

    def _plan_geometry_si(
        self,
        asset_id: str,
        target_dims: list[float],
        unit: str = "m",
        mesh_path: str | None = None,
    ) -> dict[str, Any]:
        return self._geo.plan_and_validate(asset_id=asset_id, target_dims=target_dims, unit=unit, mesh_path=mesh_path)

    def _render_shot(
        self,
        run_id: str,
        scene_id: str,
        shot_id: str,
        prompt: str,
        model_name: str | None = None,
        revision: int = 1,
        image_style: str | None = None,
    ) -> dict[str, Any]:
        pos_prompt, neg_prompt = apply_image_style(prompt, image_style)
        out_png = resolve_contained_path(run_id, "frames", f"{shot_id}.png")
        out_png.parent.mkdir(parents=True, exist_ok=True)
        meta = self._comfy.render_to_png(
            out_path=out_png,
            scene_id=scene_id,
            shot_id=shot_id,
            frame_id=f"{shot_id}_F01",
            prompt=pos_prompt,
            revision=revision,
            model_name=model_name,
        )
        return {
            "shot_id": shot_id,
            "path": str(out_png),
            "bytes": out_png.stat().st_size if out_png.exists() else 0,
            "meta": meta,
        }

    def _check_gates(self, run_id: str) -> dict[str, Any]:
        return check_all_gates(run_id)
