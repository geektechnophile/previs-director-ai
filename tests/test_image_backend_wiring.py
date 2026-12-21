"""Regression tests for Studio image-backend wiring.

Bug covered: Phase 1/Phase 2 buttons sent only ``model_name``; the backend
always resolved to the placeholder adapter, so frames came from
``local_placeholder``/``pillow_card_stub`` even when the user picked a live
model, and the API forced the LLM planner (Ollama DNS fallback spam).
"""

from __future__ import annotations

import io
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from previs.api.app import app
from previs.model_adapters.registry import (
    AdapterUnavailableError,
    ComfyUIHttpAdapter,
    LocalPlaceholderAdapter,
    resolve_image_adapter,
)

SCRIPT = (
    "EXT. NEON ELEVATED STATION - NIGHT\n"
    "Lone courier Mara adjusts her black leather satchel beside her cracked smartwatch.\n"
    "INT. ABANDONED SERVER VAULT - NIGHT\n"
    "Mara grabs the gold neural drive as a security drone descends."
)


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


@pytest.fixture()
def comfy_down(monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    monkeypatch.setenv("COMFYUI_URL", f"http://127.0.0.1:{_closed_port()}")
    return f"http://127.0.0.1:{_closed_port()}"


def test_explicit_comfyui_unreachable_raises_loudly(comfy_down):
    with pytest.raises(AdapterUnavailableError, match="ComfyUI unreachable"):
        resolve_image_adapter(adapter_override="comfyui")


def test_implicit_default_remains_placeholder(monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    adapter = resolve_image_adapter()
    assert isinstance(adapter, LocalPlaceholderAdapter)


def test_phase1_502_when_comfyui_requested_but_down(client, comfy_down):
    res = client.post(
        "/runs/backend_down_p1/assets/extract-and-generate",
        json={
            "project_id": "proj_test",
            "screenplay_text": SCRIPT,
            "image_style": "sketch_line_drawing",
            "model_name": "flux-1-schnell",
            "image_backend": "comfyui",
            "generate_sheets": True,
        },
    )
    assert res.status_code == 502
    body = res.json()
    assert "ComfyUI unreachable" in body["detail"]
    assert body["requested_backend"] == "comfyui"
    # Assets are still returned for inspection, but none may claim a render.
    assert body["assets"]


def test_phase2_backend_unavailable_not_silent_placeholder(client, comfy_down):
    res = client.post(
        "/runs/backend_down_p2/agent/run",
        json={
            "project_id": "proj_test",
            "screenplay_text": SCRIPT,
            "image_style": "sketch_line_drawing",
            "model_name": "flux-1-schnell",
            "image_backend": "comfyui",
            "max_steps": 30,
            "max_budget_usd": 5.0,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["final_status"] == "backend_unavailable"
    assert "ComfyUI unreachable" in (body["state"]["last_error"] or "")


def test_placeholder_run_uses_deterministic_planner(client, monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    res = client.post(
        "/runs/backend_ph/agent/run",
        json={
            "project_id": "proj_test",
            "screenplay_text": SCRIPT,
            "image_style": "sketch_line_drawing",
            "model_name": "flux-1-schnell",
            "image_backend": "placeholder",
            "max_steps": 30,
            "max_budget_usd": 5.0,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["final_status"] == "completed"
    decisions = [h["decision"] for h in body["state"]["history"]]
    assert {d["planner_source"] for d in decisions} == {"deterministic"}
    assert all(not d.get("fallback_reason") for d in decisions)


class _MockComfyUI(BaseHTTPRequestHandler):
    prompts: ClassVar[list[dict]] = []
    png: ClassVar[bytes] = b""

    def log_message(self, *args):  # silence test output
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/system_stats"):
            self._json({"system": {"os": "mock"}})
        elif self.path.startswith("/history/"):
            pid = self.path.split("/")[-1]
            self._json({pid: {"outputs": {"9": {"images": [{"filename": "o.png", "subfolder": "", "type": "output"}]}}}})
        elif self.path.startswith("/view"):
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(self.png)))
            self.end_headers()
            self.wfile.write(self.png)
        else:
            self._json({}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        if self.path.startswith("/prompt"):
            self.prompts.append(json.loads(body.decode())["prompt"])
            self._json({"prompt_id": "mock-1"})
        elif self.path.startswith("/upload/image"):
            self._json({"name": "ref.png", "subfolder": "", "type": "input"})
        else:
            self._json({}, 404)


@pytest.fixture()
def mock_comfyui(monkeypatch):
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (10, 20, 30)).save(buf, format="PNG")
    _MockComfyUI.png = buf.getvalue()
    _MockComfyUI.prompts = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockComfyUI)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    monkeypatch.setenv("COMFYUI_URL", f"http://127.0.0.1:{port}")
    yield server
    server.shutdown()


def test_comfyui_adapter_actually_renders_flux(tmp_path: Path, mock_comfyui):
    adapter = resolve_image_adapter(adapter_override="comfyui", strict=True)
    assert isinstance(adapter, ComfyUIHttpAdapter)
    out = tmp_path / "frame.png"
    meta = adapter.render_to_png(
        out_path=out,
        scene_id="SC_01",
        shot_id="SH_01",
        frame_id="FRM_001",
        prompt="courier on neon station platform",
        revision=1,
        model_name="flux-1-schnell",
    )
    assert meta["adapter"] == "comfyui_http"
    assert meta["live_backend"] is True
    assert meta["is_placeholder"] is False
    assert out.exists() and out.stat().st_size > 0
    # The submitted workflow must be the FLUX (GGUF unet) workflow.
    assert _MockComfyUI.prompts, "adapter never called ComfyUI /prompt"
    workflow = _MockComfyUI.prompts[0]
    assert any(node.get("class_type") == "UnetLoaderGGUF" for node in workflow.values())


def test_comfyui_candidates_default_falls_back_to_localhost():
    from previs.model_adapters.registry import _comfyui_candidates

    assert _comfyui_candidates("http://host.docker.internal:8188") == [
        "http://host.docker.internal:8188",
        "http://127.0.0.1:8188",
    ]
    # An explicitly configured non-default URL is respected as-is.
    assert _comfyui_candidates("http://127.0.0.1:9999") == ["http://127.0.0.1:9999"]
    assert _comfyui_candidates("http://192.168.1.50:8188/") == ["http://192.168.1.50:8188"]


def test_resolve_falls_back_to_localhost_for_default_url(monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    monkeypatch.setenv("COMFYUI_URL", "http://host.docker.internal:8188")
    monkeypatch.setattr(
        ComfyUIHttpAdapter,
        "health_check",
        lambda self: self.base_url == "http://127.0.0.1:8188",
    )
    adapter = resolve_image_adapter(adapter_override="comfyui", strict=True)
    assert isinstance(adapter, ComfyUIHttpAdapter)
    assert adapter.base_url == "http://127.0.0.1:8188"


def test_image_adapter_protocol_parity_and_no_signature_guessing():
    """Roadmap 15: one uniform render_to_png protocol for every adapter;
    call sites must not use inspect.signature argument guessing."""
    import inspect
    from pathlib import Path

    from previs.model_adapters.registry import (
        ComfyUIHttpAdapter,
        LocalPlaceholderAdapter,
    )

    required = {
        "out_path", "scene_id", "shot_id", "frame_id", "prompt", "revision",
        "model_name", "negative_prompt", "image_style", "reference_image_path", "denoise",
    }
    for cls in (LocalPlaceholderAdapter, ComfyUIHttpAdapter):
        params = set(inspect.signature(cls.render_to_png).parameters)
        assert required <= params, f"{cls.__name__} missing protocol params: {required - params}"

    src = Path(__file__).resolve().parent.parent / "src" / "previs"
    for rel in ("agents/asset_bible.py", "agents/multi_angle_generator.py", "agents/workers.py"):
        text = (src / rel).read_text(encoding="utf-8")
        assert "inspect.signature(" not in text, f"{rel} still guesses adapter arguments"
