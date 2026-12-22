"""Phase A capability upgrades (Prototype Value roadmap):

- cad_step: CadQuery is now a core dependency; STEP export is the
  default-profile behaviour, with a JSON-spec fallback only when the
  library is genuinely absent.
- static_physics_checks: densities resolve from a bundled sourced
  material table before falling back to labelled category estimates.
- rigging: skin weights are generated onto available meshes
  (status "skinned"); mesh-less assets stay honestly "skeleton_only".
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from previs.agents.cad_agent import CADAgent
from previs.agents.domain.densities import lookup_sourced_density
from previs.agents.geometry_agent import GeometryAgent
from previs.agents.rigging_agent import RiggingAgent
from previs.agents.simulation_agent import SimulationAgent
from previs.domain.models.asset import (
    AssetIdentity,
    MaterialAsset,
    UniversalAsset,
)
from previs.services.capabilities import build_capability_report


def _cadquery_importable() -> bool:
    try:
        import cadquery  # noqa: F401

        return True
    except Exception:
        return False


HAS_CADQUERY = _cadquery_importable()
HAS_TRIMESH = importlib.util.find_spec("trimesh") is not None


def _status(cap_id: str) -> str:
    report = build_capability_report()
    return {c["id"]: c["status"] for c in report["capabilities"]}[cap_id]


# --- sourced densities ---------------------------------------------------

def test_density_table_hits_and_misses():
    assert lookup_sourced_density("oak")[0] == 720.0
    assert lookup_sourced_density("Stainless Steel")[0] == 7900.0  # longest keyword wins
    assert lookup_sourced_density("cast iron")[0] == 7200.0
    assert lookup_sourced_density("unobtainium") is None


def test_physics_uses_sourced_table_for_named_materials():
    asset = UniversalAsset(
        identity=AssetIdentity(
            asset_id="AST_TABLE", canonical_name="oak table", domain="other", category="prop_or_object"
        ),
        materials=[
            MaterialAsset(material_id="m1", physical_material="oak", shader_model="pbr_metallic_roughness")
        ],
        geometry={"mode": "none", "dimensions": {"bounding_size_estimate": {"value": 0.4, "unit": "m"}}},
    )
    assert GeometryAgent().run(asset, run_id="density_run")["executed"] is True
    sim = SimulationAgent().run(asset)
    assert sim["density_source"].startswith("sourced_table:")
    assert sim["density_kg_m3"] == 720.0


def test_physics_generic_asset_still_labelled_estimate():
    asset = UniversalAsset(
        identity=AssetIdentity(
            asset_id="AST_CRATE2", canonical_name="crate", domain="other", category="prop_or_object"
        ),
        geometry={"mode": "none", "dimensions": {"bounding_size_estimate": {"value": 0.4, "unit": "m"}}},
    )
    assert GeometryAgent().run(asset, run_id="density_run2")["executed"] is True
    sim = SimulationAgent().run(asset)
    assert sim["density_source"] == "category_estimate"


# --- rigging skin weights -------------------------------------------------

@pytest.mark.skipif(not HAS_TRIMESH, reason="trimesh not installed")
def test_rigging_generates_skin_weights_on_mesh(tmp_path):
    import trimesh

    mesh_path = tmp_path / "body_box.obj"
    trimesh.creation.box(extents=[0.4, 0.25, 1.7]).export(str(mesh_path))
    asset = UniversalAsset(
        identity=AssetIdentity(
            asset_id="AST_BODY", canonical_name="body", domain="biological", category="human"
        ),
        geometry={"mode": "proxy_box", "mesh_uri": str(mesh_path)},
    )
    result = RiggingAgent().run(asset, run_id="skin_run")
    assert result["status"] == "skinned"
    assert result["skin_weights"]["method"] == "inverse_distance_squared_to_bone_segments_top4"
    assert result["rig_path"] and Path(result["rig_path"]).is_file()

    rig = json.loads(Path(result["rig_path"]).read_text(encoding="utf-8"))
    weights = rig["skin_weights"]["weights"]
    assert weights, "no per-vertex weights stored"
    for per_vertex in weights:
        assert per_vertex, "vertex without influences"
        assert sum(w for _, w in per_vertex) == pytest.approx(1.0, abs=0.01)
    # The topmost influences should include the head/neck bones.
    bone_names = rig["skin_weights"]["bone_names"]
    top_bones = {bone_names[idx] for idx, _ in weights[-1]}
    assert top_bones & {"head", "neck"}


def test_rigging_without_mesh_stays_skeleton_only():
    asset = UniversalAsset(
        identity=AssetIdentity(
            asset_id="AST_NOMESH", canonical_name="ghost", domain="biological", category="human"
        )
    )
    result = RiggingAgent().run(asset)
    assert result["status"] == "skeleton_only"
    assert result["skin_weights"] == "not_generated_requires_skinned_mesh"


# --- CAD STEP --------------------------------------------------------------

@pytest.mark.skipif(not HAS_CADQUERY, reason="cadquery not installed in this environment")
def test_cad_agent_exports_valid_step():
    asset = UniversalAsset(
        identity=AssetIdentity(
            asset_id="AST_BRACKET", canonical_name="bracket", domain="other", category="prop_or_object"
        ),
        geometry={"mode": "none", "dimensions": {"bounding_size_estimate": {"value": 0.3, "unit": "m"}}},
    )
    result = CADAgent().run(asset, run_id="cad_run")
    assert result["executed"] is True
    assert result["backend"] == "cadquery_step"
    step_path = Path(result["cad_step_uri"])
    assert step_path.is_file()
    head = step_path.read_text(encoding="utf-8", errors="ignore")[:200]
    assert "ISO-10303-21" in head


# --- registry statuses ------------------------------------------------------

def test_phase_a_capability_statuses():
    assert _status("static_physics_checks") == "implemented"
    assert _status("rigging") == "implemented"
    # CAD is implemented exactly when the (now core) library is present.
    assert _status("cad_step") == ("implemented" if HAS_CADQUERY else "partial")
