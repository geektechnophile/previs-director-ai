"""Image-to-3D adapter tests (roadmap 9a): Route-A reconstruction through a
mock service, with labelled proxy fallback when unavailable/unconfigured.
"""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

pytest.importorskip("trimesh", reason="geometry extra not installed")

from previs.agents.geometry_agent import GeometryAgent  # noqa: E402
from previs.domain.models.asset import AssetIdentity, UniversalAsset  # noqa: E402
from previs.services.artifact_store import resolve_contained_path  # noqa: E402


def _glb_bytes(extents=(2.0, 2.0, 2.0)) -> bytes:
    import trimesh

    return trimesh.creation.box(extents=extents).export(file_type="glb")


class _MockImage3D(BaseHTTPRequestHandler):
    glb: bytes = b""

    def log_message(self, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/health"):
            self._json({"ok": True})
        elif self.path.startswith("/jobs/"):
            self._json({"status": "completed", "glb_url": "/files/out.glb"})
        elif self.path.startswith("/files/"):
            self.send_response(200)
            self.send_header("Content-Type", "model/gltf-binary")
            self.send_header("Content-Length", str(len(self.glb)))
            self.end_headers()
            self.wfile.write(self.glb)
        else:
            self._json({}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        if self.path.startswith("/image-to-3d"):
            self._json({"job_id": "job-1"})
        else:
            self._json({}, 404)


@pytest.fixture()
def mock_image3d(monkeypatch):
    _MockImage3D.glb = _glb_bytes()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockImage3D)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("PREVIS_IMAGE3D_URL", f"http://127.0.0.1:{port}")
    yield server
    server.shutdown()


def _asset() -> UniversalAsset:
    return UniversalAsset(
        identity=AssetIdentity(
            asset_id="AST_MARA",
            canonical_name="Mara",
            domain="biological",
            category="human",
        )
    )


def _write_front_image(run_id: str, asset_id: str) -> None:
    path = resolve_contained_path(run_id, "assets", asset_id, "front_rev1.png")
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), (200, 30, 30)).save(path)


def test_route_a_reconstructs_and_rescales(mock_image3d):
    _write_front_image("img3d_run", "AST_MARA")
    asset = _asset()
    report = GeometryAgent().run(asset, run_id="img3d_run")
    assert report["executed"] is True
    assert report["geometry_mode"] == "image_to_3d"
    assert asset.geometry.mode == "image_to_3d"
    assert report["image3d_attempt"]["ok"] is True
    # Service returned 2m box; biological default height extent max is 1.7.
    assert report["topology"]["extents_m"][2] == pytest.approx(1.7, abs=0.01)
    assert report["image3d_attempt"]["scale_factor"] == pytest.approx(0.85, abs=0.01)
    assert Path(asset.geometry.mesh_uri).is_file()
    # Persisted round-trip must re-validate (mode literal includes image_to_3d).
    UniversalAsset.model_validate(asset.model_dump(mode="json"))


def test_unconfigured_falls_back_to_proxy(monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE3D_URL", raising=False)
    from previs.config.settings import settings

    monkeypatch.setattr(settings, "image3d_url", "")
    asset = _asset()
    report = GeometryAgent().run(asset, run_id="img3d_run2")
    assert report["geometry_mode"] == "proxy_box"
    assert report["image3d_attempt"]["configured"] is False


def test_unreachable_service_falls_back_loudly(monkeypatch):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv("PREVIS_IMAGE3D_URL", f"http://127.0.0.1:{port}")
    _write_front_image("img3d_run3", "AST_MARA")
    asset = _asset()
    report = GeometryAgent().run(asset, run_id="img3d_run3")
    assert report["geometry_mode"] == "proxy_box"
    assert report["image3d_attempt"]["ok"] is False
    assert "proxy_box used" in report["image3d_attempt"]["reason"]
