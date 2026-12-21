"""Live adapter probe tests (roadmap item 1): /health must show whether
optional adapters are actually reachable, not just installed/configured.
"""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from previs.api.app import app
from previs.services.adapter_probes import clear_probe_cache, probe_adapters


@pytest.fixture(autouse=True)
def _fresh_probes():
    clear_probe_cache()
    yield
    clear_probe_cache()


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def _closed_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class _MockServices(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture()
def mock_services(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockServices)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("COMFYUI_URL", f"http://127.0.0.1:{port}")
    clear_probe_cache()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_comfyui_probe_reachable(mock_services):
    result = probe_adapters(force=True)
    comfy = result["comfyui"]
    assert comfy["reachable"] is True
    assert comfy["reachable_url"] == mock_services


def test_comfyui_probe_unreachable_lists_candidates(monkeypatch):
    monkeypatch.setenv("COMFYUI_URL", f"http://127.0.0.1:{_closed_port()}")
    result = probe_adapters(force=True)
    comfy = result["comfyui"]
    assert comfy["reachable"] is False
    assert comfy["candidates"] == [comfy["configured_url"]]


def test_llm_probe_disabled_in_deterministic_profile(monkeypatch):
    from previs.config.settings import settings

    monkeypatch.setattr(settings, "planner_backend", "deterministic")
    monkeypatch.setattr(settings, "vlm_enabled", False)
    result = probe_adapters(force=True)
    assert result["llm"]["enabled"] is False
    assert result["llm"]["reachable"] is None
    assert result["vlm"]["enabled"] is False
    assert result["vlm"]["reachable"] is None


def test_health_includes_live_adapters(client, mock_services):
    res = client.get("/health")
    assert res.status_code == 200
    adapters = res.json()["adapters"]
    assert {"comfyui", "llm", "vlm", "trimesh", "cadquery", "ffmpeg"} <= set(adapters)
    assert adapters["comfyui"]["reachable"] is True


def test_studio_shows_adapter_status_panel(client):
    res = client.get("/studio")
    assert res.status_code == 200
    from previs.api.studio_static import studio_dist_dir

    if studio_dist_dir() is not None:
        # React build: adapter chips are rendered by the SPA (bundle markers
        # are asserted in tests/test_studio_react.py).
        assert 'id="root"' in res.text
    else:
        assert 'id="adapterStatus"' in res.text
        assert "refreshAdapterStatus" in res.text


def test_capabilities_live_probe_reports_offline_honestly():
    """Roadmap 16: /capabilities carries a live ComfyUI object_info probe;
    with no server configured/reachable it must say reachable=False."""
    from fastapi.testclient import TestClient

    from previs.api.app import app
    from previs.services.capabilities import (
        build_capability_report,
        probe_comfyui_object_info,
    )

    probe = probe_comfyui_object_info()
    assert probe["reachable"] is False  # nothing listens in the test env

    report = build_capability_report(probe_live=True)
    assert report["live"]["comfyui_object_info"]["reachable"] is False

    client = TestClient(app)
    with __import__("unittest.mock", fromlist=["mock"]).patch.dict(
        "os.environ", {"PREVIS_COMFYUI_URL": "http://127.0.0.1:9"}, clear=False
    ):
        resp = client.get("/capabilities")
    assert resp.status_code == 200
    assert resp.json()["live"]["comfyui_object_info"]["reachable"] is False
