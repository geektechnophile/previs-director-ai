"""Enrichment wiring tests (roadmap items 6/8): specialist enrichment runs
with contained run paths, so geometry artefacts exist on disk and the
physics branch can actually load them; parallel enrichment preserves order.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("trimesh", reason="geometry extra not installed")

from previs.agents.domain.specialists import enrich_assets_parallel  # noqa: E402
from previs.agents.unified_pipeline import ensure_assets_extracted  # noqa: E402

SCRIPT = (
    "EXT. NEON ELEVATED STATION - NIGHT\n"
    "Lone courier Mara adjusts her black leather satchel beside her cracked smartwatch.\n"
    "INT. ABANDONED SERVER VAULT - NIGHT\n"
    "Mara grabs the gold neural drive as a security drone descends.\n"
)


def test_ensure_assets_writes_geometry_and_simulates():
    bible = ensure_assets_extracted(
        run_id="enrich_run",
        project_id="proj_test",
        screenplay_text=SCRIPT,
        image_style="storyboard",
    )
    assert len(bible.assets) >= 2
    for asset in bible.assets:
        # run_id plumbing: mesh artefacts must exist under this run.
        assert asset.geometry.mesh_uri, f"{asset.identity.asset_id}: no mesh_uri (run_id not threaded?)"
        assert Path(asset.geometry.mesh_uri).is_file(), asset.geometry.mesh_uri
        # Physics must have executed against the real mesh file.
        assert asset.simulation.status == "completed", (
            f"{asset.identity.asset_id}: simulation status={asset.simulation.status}"
        )
        assert asset.domain_spec.get("specialist_results"), asset.identity.asset_id


def test_parallel_enrichment_preserves_order():
    bible = ensure_assets_extracted(
        run_id="enrich_run2",
        project_id="proj_test",
        screenplay_text=SCRIPT,
        image_style="storyboard",
    )
    before = [a.identity.asset_id for a in bible.assets]
    results = enrich_assets_parallel(list(bible.assets), run_id="enrich_run2")
    after = [a.identity.asset_id for a in bible.assets]
    assert before == after
    assert len(results) == len(before)
    assert all("domain_evaluator" in r for r in results)


def test_physics_tipover_and_sourced_density():
    """Physics results change predictably with geometry and density (#9c)."""
    from previs.agents.geometry_agent import GeometryAgent
    from previs.agents.simulation_agent import SimulationAgent
    from previs.domain.models.asset import (
        AssetIdentity,
        MaterialAsset,
        TrackedProperty,
        UniversalAsset,
    )

    asset = UniversalAsset(
        identity=AssetIdentity(asset_id="AST_CRATE", canonical_name="crate", domain="other", category="prop_or_object"),
        geometry={"mode": "none", "dimensions": {"bounding_size_estimate": {"value": 0.4, "unit": "m"}}},
    )
    report = GeometryAgent().run(asset, run_id="phys_run")
    assert report["executed"] is True
    sim = SimulationAgent().run(asset)
    assert sim["executed"] is True
    assert sim["density_source"] == "category_estimate"
    assert "tip_over_angle_deg" in sim and "stability_class" in sim
    assert sim["ground_contact_ok"] is True
    assert sim["degenerate_faces"] == 0
    assert sim["checks"] and all(c["passed"] for c in sim["checks"])

    # Sourced density (material measured property) drives mass = rho * V.
    asset.materials.append(
        MaterialAsset(
            material_id="mat_crate",
            physical_material="pine",
            measured_or_reference_properties={"density_kg_m3": 500.0},
        )
    )
    sim2 = SimulationAgent().run(asset)
    assert sim2["density_source"] == "sourced_property"
    assert sim2["density_kg_m3"] == 500.0
    assert sim2["mass_kg"] == round(500.0 * sim2["volume_m3"], 3)
    # And a TrackedProperty with measured provenance also wins.
    asset.materials.clear()
    asset.properties.append(
        TrackedProperty(property_id="p_density", name="density", value=300.0, unit="kg/m3", provenance="measured")
    )
    sim3 = SimulationAgent().run(asset)
    assert sim3["density_source"] == "sourced_property"
    assert sim3["mass_kg"] == round(300.0 * sim3["volume_m3"], 3)
