"""Rigging skeleton + procedural PBR map tests (roadmap 9b/9d)."""

from __future__ import annotations

from pathlib import Path

from previs.agents.material_agent import MaterialAgent
from previs.agents.rigging_agent import RiggingAgent
from previs.domain.models.asset import AssetIdentity, MaterialAsset, UniversalAsset


def _asset(asset_id="AST_X", domain="biological", category="human", **kw):
    return UniversalAsset(
        identity=AssetIdentity(asset_id=asset_id, canonical_name=asset_id, domain=domain, category=category),
        **kw,
    )


def test_humanoid_skeleton_valid_and_written():
    asset = _asset()
    result = RiggingAgent().run(asset, run_id="rig_run")
    assert result["executed"] is True
    assert result["status"] == "skeleton_only"
    assert result["kind"] == "humanoid"
    assert result["joint_count"] >= 15
    assert result["validation"]["valid"] is True
    assert result["skin_weights"] == "not_generated_requires_skinned_mesh"
    assert result["rig_path"] and Path(result["rig_path"]).is_file()


def test_quadruped_skeleton():
    asset = _asset(asset_id="AST_DOG", category="dog")
    result = RiggingAgent().run(asset)
    assert result["kind"] == "quadruped"
    assert result["validation"]["valid"] is True


def test_static_prop_is_not_rigged_explicitly():
    asset = _asset(asset_id="AST_SATCHEL", domain="other", category="prop_or_object")
    result = RiggingAgent().run(asset, run_id="rig_run2")
    assert result["executed"] is False
    assert result["status"] == "not_rigged"


def test_procedural_maps_generated_deterministically():
    asset = _asset(asset_id="AST_MAT")
    asset.materials.append(
        MaterialAsset(material_id="mat_steel", physical_material="steel", base_color="#8a8f98", roughness=0.35, metallic=0.9)
    )
    result = MaterialAgent().run(asset, run_id="mat_run")
    assert result["executed"] is True
    assert result["maps_present"] == 3
    mat = asset.materials[0]
    assert set(mat.maps) == {"base_color", "roughness", "normal"}
    for path in mat.maps.values():
        assert Path(path).is_file()
    first = Path(mat.maps["base_color"]).read_bytes()
    # Regeneration with a cleared map slot is byte-identical (seeded).
    mat.maps = {}
    MaterialAgent().run(asset, run_id="mat_run")
    assert Path(mat.maps["base_color"]).read_bytes() == first
    assert mat.measured_or_reference_properties["maps_generated"] == "procedural_v1"


def test_material_without_run_id_writes_nothing():
    asset = _asset(asset_id="AST_MAT2")
    result = MaterialAgent().run(asset)
    assert result["maps_present"] == 0
    assert "run_id required" in (result["reason"] or "")
