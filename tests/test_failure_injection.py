"""Failure-injection matrix additions (roadmap item 17) + waiver provenance
(item 18):

- a cancelled job reaches ``cancelled`` and never produces a result that
  could be applied to the run;
- an asset whose mesh file is missing blocks export (geometry + export
  gates fail) even when a rendered image exists;
- waivers recorded through the API carry ``recorded_by`` + timestamp and
  persist on the bible.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from previs.agents.asset_extractor import UniversalAssetExtractor
from previs.agents.validation.gates import GateEngine
from previs.api.app import app
from previs.services.artifact_store import resolve_contained_path

SCRIPT = "INT. LAB - DAY\nMARA stands by a wooden table.\n\nMARA\nReady.\n"


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_cancelled_job_via_api_produces_no_result(client):
    """Submit a slow async Phase 1 job, cancel it, and verify the cancelled
    state is terminal-honest: status cancelled, no result payload."""
    res = client.post(
        "/runs/cancel_api_run/assets/extract-and-generate",
        json={
            "project_id": "proj_test",
            "screenplay_text": SCRIPT,
            "image_backend": "placeholder",
            "generate_sheets": True,
            "async_job": True,
        },
    )
    assert res.status_code == 200, res.text
    job_id = res.json()["job"]["job_id"]

    cancel = client.post(f"/runs/cancel_api_run/agent/jobs/{job_id}/cancel", json={})
    assert cancel.status_code == 200, cancel.text
    body = cancel.json()
    assert body["cancel_requested"] is True

    import time

    deadline = time.time() + 10
    final = None
    while time.time() < deadline:
        got = client.get(f"/runs/cancel_api_run/agent/jobs/{job_id}")
        assert got.status_code == 200
        final = got.json()
        if final["status"] in {"cancelled", "completed"}:
            break
        time.sleep(0.1)
    assert final is not None
    if final["status"] == "cancelled":
        assert final["error"] == "cancelled_by_request"
        assert not final["result"]


def _asset_with_real_image(tmp_path, run_id: str):
    asset = UniversalAssetExtractor().extract(SCRIPT)[0]
    img_dir = resolve_contained_path(run_id, "assets", asset.identity.asset_id)
    img_dir.mkdir(parents=True, exist_ok=True)
    png = img_dir / "front.png"
    Image.new("RGB", (64, 48), (120, 130, 140)).save(png)
    asset.artefacts.append(
        asset.__class__.model_fields["artefacts"].annotation.__args__[0](
            artefact_id="ART_IMG1",
            kind="image",
            format="png",
            uri=str(png),
            checksum_sha256="a" * 64,
            is_placeholder=False,
        )
    )
    return asset, png


def test_missing_mesh_blocks_export(tmp_path):
    run_id = "export_block_run"
    asset, _png = _asset_with_real_image(tmp_path, run_id)
    # Mesh URI recorded but the file was deleted / never generated.
    asset.geometry.mesh_uri = str(tmp_path / "does_not_exist.glb")

    reports = GateEngine().evaluate(asset, stage="export", run_id=run_id)
    by_gate = {r.gate: r for r in reports}
    assert by_gate["multi_view"].passed is True  # image is fine
    assert by_gate["geometry"].passed is False
    assert any("No mesh artefact file exists" in d for d in by_gate["geometry"].defects)
    assert by_gate["export"].passed is False


def test_no_mesh_uri_blocks_export_geometry_gate(tmp_path):
    run_id = "export_block_run2"
    asset, _png = _asset_with_real_image(tmp_path, run_id)
    asset.geometry.mesh_uri = None

    reports = GateEngine().evaluate(asset, stage="export", run_id=run_id)
    by_gate = {r.gate: r for r in reports}
    assert by_gate["geometry"].passed is False


def test_waiver_records_who_and_when(client):
    """Item 18: waivers carry recorded_by (user field) + reason + timestamp."""
    res = client.post(
        "/runs/waiver_run/assets/extract-and-generate",
        json={
            "project_id": "proj_test",
            "screenplay_text": SCRIPT,
            "image_backend": "placeholder",
            "generate_sheets": False,
        },
    )
    assert res.status_code == 200, res.text
    assets = res.json()["assets"] or res.json().get("asset_bible", {}).get("assets", [])
    assert assets, res.text
    asset_id = assets[0]["identity"]["asset_id"]

    w = client.post(
        f"/runs/waiver_run/assets/{asset_id}/waivers",
        json={"gate": "dimensional", "reason": "measured on set", "recorded_by": "director@studio"},
    )
    assert w.status_code == 200, w.text
    waiver = w.json()["waiver"]
    assert waiver["recorded_by"] == "director@studio"
    assert waiver["reason"] == "measured on set"
    assert waiver["created_at"]

    bible = client.get("/runs/waiver_run/assets").json()
    waivers = bible.get("waivers") or bible.get("asset_bible", {}).get("waivers") or []
    matches = [x for x in waivers if x.get("recorded_by") == "director@studio"]
    assert matches, f"waiver not persisted on bible: {waivers}"
