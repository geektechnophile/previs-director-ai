from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from previs.api.app import app

SCRIPT = """INT. BUNKER - NIGHT
Wide shot of a command bunker. MARA stands by a metal table.

MARA
We move at dawn.
"""


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_health_endpoints(client: TestClient):
    assert client.get("/healthz").json() == {"status": "ok"}
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["status"] == "ok"
    caps = client.get("/capabilities")
    assert caps.status_code == 200
    ids = {c["id"] for c in caps.json()["capabilities"]}
    assert "screenplay_parsing" in ids and "rigging" in ids


def test_agent_health_and_audit(client: TestClient):
    health = client.get("/runs/api_health_1/agent/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    audit = client.get("/runs/api_health_1/agent/audit")
    assert audit.status_code == 200
    assert audit.json()["entries"] == []


def test_step_is_single_action_and_run_completes(client: TestClient):
    step = client.post(
        "/runs/api_step_1/agent/step",
        json={"project_id": "p1", "screenplay_text": SCRIPT, "default_frame_count": 1, "max_steps": 24, "max_budget_usd": 2.0},
    )
    assert step.status_code == 200
    body = step.json()
    assert body["steps_executed"] == 1
    assert body["state"]["step_count"] == 1
    assert body["state"]["frames_count"] == 0

    run = client.post(
        "/runs/api_step_1/agent/run",
        json={"project_id": "p1", "screenplay_text": SCRIPT, "default_frame_count": 1, "max_steps": 24, "max_budget_usd": 2.0},
    )
    assert run.status_code == 200
    assert run.json()["final_status"] == "completed"
    assert run.json()["manifest_ready"] is True

    state = client.get("/runs/api_step_1/agent/state")
    assert state.status_code == 200 and state.json()["status"] == "completed"
    audit = client.get("/runs/api_step_1/agent/audit")
    assert audit.status_code == 200 and len(audit.json()["entries"]) >= 2


def test_asset_approval_blocked_without_waivers(client: TestClient):
    extracted = client.post(
        "/runs/api_assets_1/assets/extract-and-generate",
        json={"project_id": "p1", "screenplay_text": SCRIPT, "generate_sheets": True},
    )
    assert extracted.status_code == 200
    assets = extracted.json()["assets"]
    assert assets
    asset_id = assets[0]["identity"]["asset_id"]
    approve = client.post(f"/runs/api_assets_1/assets/{asset_id}/approve")
    assert approve.status_code == 409
    detail = approve.json()["detail"]
    assert detail["message"] == "Approval blocked by gates"
    assert {f["gate"] for f in detail["failed_gates"]} >= {"dimensional"}


def test_shot_approve_persists_and_unknown_414(client: TestClient):
    run = client.post(
        "/runs/api_shots_1/agent/run",
        json={"project_id": "p1", "screenplay_text": SCRIPT, "default_frame_count": 1, "max_steps": 24, "max_budget_usd": 2.0},
    )
    assert run.status_code == 200 and run.json()["final_status"] == "completed"
    approve = client.post("/runs/api_shots_1/agent/shots/SH_001/approve")
    assert approve.status_code == 200 and approve.json()["status"] == "approved"
    missing = client.post("/runs/api_shots_1/agent/shots/SH_999/approve")
    assert missing.status_code == 404


def test_artifact_traversal_blocked(client: TestClient):
    resp = client.get("/runs/api_step_1/agent/artifacts/../../etc/passwd")
    assert resp.status_code in {400, 404}


def test_studio_page_loads(client: TestClient):
    page = client.get("/studio")
    assert page.status_code == 200
    assert "Previs" in page.text
