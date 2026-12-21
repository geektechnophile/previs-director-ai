"""Studio surfacing tests: camera plans on frames (#3) and evidence
rendering in the Asset Bible (#4)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from previs.api.app import app
from previs.api.studio_static import studio_dist_dir


def _react_build_present() -> bool:
    return studio_dist_dir() is not None

SCRIPT = (
    "EXT. NEON ELEVATED STATION - NIGHT\n"
    "Wide shot: Lone courier Mara adjusts her black leather satchel beside her cracked smartwatch.\n"
    "INT. ABANDONED SERVER VAULT - NIGHT\n"
    "Close-up on Mara as she grabs the gold neural drive.\n"
)


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_frame_records_carry_camera_plan(client, monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    res = client.post(
        "/runs/camera_run/agent/run",
        json={
            "project_id": "proj_test",
            "screenplay_text": SCRIPT,
            "image_backend": "placeholder",
            "image_style": "sketch_line_drawing",
            "max_steps": 30,
            "max_budget_usd": 5.0,
        },
    )
    assert res.status_code == 200
    assert res.json()["final_status"] == "completed"
    frames = [
        rec["tool_output"]
        for rec in res.json()["state"]["history"]
        if (rec.get("tool_output") or {}).get("frame_id") and (rec.get("tool_output") or {}).get("camera")
    ]
    assert frames, "no frame records with camera plan"
    cam = frames[0]["camera"]
    assert "framing" in cam and "lens_mm" in cam and "movement" in cam


def test_studio_renders_camera_and_evidence(client):
    res = client.get("/studio")
    assert res.status_code == 200
    if _react_build_present():
        # React build is served; legacy inline markup is replaced.
        assert 'id="root"' in res.text
        assert "/studio-assets/" in res.text
    else:
        assert "f.camera" in res.text  # camera line in frame cards
        assert "evById" in res.text  # evidence block in asset cards


def test_evidence_visible_in_assets_payload(client, monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    res = client.post(
        "/runs/evidence_run/assets/extract-and-generate",
        json={
            "project_id": "proj_test",
            "screenplay_text": (
                "EXT. NEON ELEVATED STATION - NIGHT\n"
                "Lone courier Mara adjusts her black leather satchel.\n"
            ),
            "image_backend": "placeholder",
            "generate_sheets": False,
        },
    )
    assert res.status_code == 200, res.text
    assets = res.json()["assets"]
    assert assets
    asset_id = assets[0]["identity"]["asset_id"]
    ev = client.post(
        f"/runs/evidence_run/assets/{asset_id}/evidence",
        json={
            "source_type": "datasheet",
            "text": "Satchel width 32 cm. Height: 24 cm.",
            "uri": "datasheet://satchel.spec",
        },
    )
    assert ev.status_code in (200, 201), ev.text
    payload = client.get("/runs/evidence_run/assets").json()
    asset = next(a for a in payload["assets"] if a["identity"]["asset_id"] == asset_id)
    assert asset["evidence"], "evidence source not persisted on asset"
    sourced = [p for p in asset["properties"] if p.get("evidence_refs")]
    assert sourced, "no property carries evidence_refs for the Studio panel"


def test_studio_is_single_workflow_with_stages_inspector(client):
    res = client.get("/studio")
    assert res.status_code == 200
    if _react_build_present():
        # The React SPA contains the merged workflow incl. stages inspector.
        assert 'id="root"' in res.text
    else:
        assert "Stage outputs (inspector)" in res.text
        assert 'id="stgRunId"' in res.text
        assert res.text.count('id="runId"') == 1  # no duplicate-id collisions after merge
        assert "Load sample screenplay" in res.text
        assert 'id="progressBar"' in res.text
    # Standalone inspector URL still works for existing bookmarks.
    assert client.get("/studio/stages").status_code == 200
