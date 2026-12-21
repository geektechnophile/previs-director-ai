from __future__ import annotations

import hashlib
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

from previs.agents.asset_extractor import UniversalAssetExtractor
from previs.agents.export_agent import ExportAgent, build_animatic_mp4, find_ffmpeg
from previs.agents.geometry_agent import GeometryAgent
from previs.agents.simulation_agent import SimulationAgent
from previs.services.capabilities import build_capability_report

HAS_TRIMESH = importlib.util.find_spec("trimesh") is not None
HAS_FFMPEG = find_ffmpeg() is not None

SCRIPT = "INT. LAB - DAY\nMARA stands by a wooden table.\n\nMARA\nReady.\n"


def _asset():
    assets = UniversalAssetExtractor().extract(SCRIPT)
    assert assets
    return assets[0]


@pytest.mark.skipif(not HAS_TRIMESH, reason="trimesh extra not installed")
def test_proxy_box_geometry_and_static_physics():
    asset = _asset()
    report = GeometryAgent().run(asset, run_id="geo_run_1")
    assert report["executed"] is True
    assert asset.geometry.mode == "proxy_box"  # labelled proxy, never reconstruction
    mesh_path = Path(asset.geometry.mesh_uri or "")
    assert mesh_path.is_file()
    topo = asset.geometry.topology_report["last_geometry_run"]["topology"]
    assert topo["is_watertight"] is True

    sim = SimulationAgent().run(asset)
    assert sim["executed"] is True
    assert asset.simulation.status == "completed"
    assert asset.simulation.parameters.get("density_source") == "category_estimate"
    assert asset.simulation.parameters.get("solver_kind") == "static_checks_tipover_contact"


@pytest.mark.skipif(HAS_TRIMESH, reason="trimesh installed; geometry unavailable path not exercised")
def test_geometry_unavailable_is_honest():
    asset = _asset()
    report = GeometryAgent().run(asset, run_id="geo_run_1")
    assert report["executed"] is False
    assert asset.geometry.mesh_uri is None


def test_animatic_without_frames_is_honest():
    result = build_animatic_mp4("export_run_1", [])
    assert result["executed"] is False
    assert result["media_ready"] is False


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not available")
def test_animatic_mp4_encodes_and_probes(tmp_path):
    from previs.model_adapters.registry import resolve_image_adapter

    frames = []
    for i in (1, 2):
        out = tmp_path / f"FRM_{i:03d}_rev1.png"
        meta = resolve_image_adapter().render_to_png(
            out_path=out, scene_id="SC_001", shot_id=f"SH_{i:03d}", frame_id=f"FRM_{i:03d}", prompt=f"Frame {i}", revision=1
        )
        assert meta.get("is_placeholder") is True
        frames.append({"artifact_path": str(out)})
    result = build_animatic_mp4("export_run_2", frames)
    assert result["media_ready"] is True
    assert Path(result["uri"]).is_file()
    probe = result.get("probe") or {}
    assert probe.get("valid_container") is True


def test_export_bundle_checksums_verify():
    from previs.model_adapters.registry import resolve_image_adapter

    frame_path = Path("unused")
    # Render one placeholder frame into the run dir via export bundle fixture path.
    from previs.services.artifact_store import resolve_contained_path

    out = resolve_contained_path("bundle_run_1", "frames", "FRM_001_rev1.png")
    resolve_image_adapter().render_to_png(
        out_path=out, scene_id="SC_001", shot_id="SH_001", frame_id="FRM_001", prompt="Bundle frame", revision=1
    )
    frames = [{"artifact_path": str(out)}]
    bundle = ExportAgent().export_bundle("bundle_run_1", frames=frames)
    assert bundle["exported"] is True
    assert Path(bundle["uri"]).is_file()
    manifest = json.loads((resolve_contained_path("bundle_run_1", "exports", "bundle_manifest.json")).read_text())
    assert manifest["files"]
    for entry in manifest["files"]:
        assert len(entry["sha256"]) == 64
    with zipfile.ZipFile(bundle["uri"]) as zf:
        names = zf.namelist()
        assert "bundle_manifest.json" in names
        assert "frames/FRM_001_rev1.png" in names
        data = zf.read("frames/FRM_001_rev1.png")
    entry = next(f for f in manifest["files"] if f["path"] == "frames/FRM_001_rev1.png")
    assert hashlib.sha256(data).hexdigest() == entry["sha256"]


def test_capability_report_matches_environment():
    report = build_capability_report()
    by_id = {c["id"]: c for c in report["capabilities"]}
    assert by_id["proxy_geometry"]["status"] == ("implemented" if HAS_TRIMESH else "partial")
    assert by_id["animatic_mp4"]["status"] == ("implemented" if HAS_FFMPEG else "partial")
    assert by_id["rigging"]["status"] == "partial"  # procedural skeletons for biological assets
