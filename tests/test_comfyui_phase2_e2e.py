"""ComfyUI Phase 2 regression tests (roadmap items 21 + 22).

Bug (item 22): Studio defaults to model ``flux-1-schnell`` + backend
``comfyui``. With a Phase 1 master-sheet reference image present, the
FLUX branch of ``ComfyUIHttpAdapter.render_to_png`` called the
non-existent ``self._upload_image_to_comfy`` and raised AttributeError
before POSTing ``/prompt`` — Phase 2 appeared to "not call ComfyUI".

These tests run a stdlib mock ComfyUI server and assert the real HTTP
traffic: ``/system_stats`` health, ``/upload/image`` for references,
``/prompt`` with correctly rewired img2img graphs, and checkpoint
resolution for SDXL. The final test drives Phase 2 directly via the API
with NO Phase 1 run first (item 21: Phase 1 is optional).
"""

from __future__ import annotations

import io
import json
import random
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

from previs.model_adapters.registry import ComfyUIHttpAdapter


def _noise_png_bytes(size=(1152, 648)) -> bytes:
    rng = random.Random(42)
    raw = bytes(rng.randrange(256) for _ in range(size[0] * size[1]))
    buf = io.BytesIO()
    Image.frombytes("L", size, raw).convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


class _MockComfy:
    def __init__(self):
        self.uploads: list[dict] = []
        self.prompts: list[dict] = []
        self.png = _noise_png_bytes()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # silence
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
                elif self.path.startswith("/object_info/CheckpointLoaderSimple"):
                    self._json(
                        {
                            "CheckpointLoaderSimple": {
                                "input": {"required": {"ckpt_name": [["my_installed_model.safetensors"]]}}
                            }
                        }
                    )
                elif self.path.startswith("/history/"):
                    self._json(
                        {
                            "prompt-1": {
                                "outputs": {
                                    "9": {
                                        "images": [
                                            {"filename": "frame_00001_.png", "subfolder": "", "type": "output"}
                                        ]
                                    }
                                }
                            }
                        }
                    )
                elif self.path.startswith("/view"):
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(outer.png)))
                    self.end_headers()
                    self.wfile.write(outer.png)
                else:
                    self._json({}, 404)

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                if self.path.startswith("/upload/image"):
                    outer.uploads.append({"bytes": len(body)})
                    self._json({"name": "uploaded_ref.png", "subfolder": "", "type": "input"})
                elif self.path.startswith("/prompt"):
                    outer.prompts.append(json.loads(body.decode("utf-8")))
                    self._json({"prompt_id": "prompt-1", "number": 1})
                else:
                    self._json({}, 404)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture()
def mock_comfy():
    with _MockComfy() as mock:
        yield mock


@pytest.fixture()
def ref_png(tmp_path: Path) -> Path:
    p = tmp_path / "master_front.png"
    Image.new("RGB", (320, 240), (10, 20, 30)).save(p)
    return p


def _last_workflow(mock: _MockComfy) -> dict:
    assert mock.prompts, "ComfyUI /prompt was never called"
    return mock.prompts[-1]["prompt"]


def test_flux_with_reference_uploads_and_prompts(tmp_path, mock_comfy, ref_png):
    adapter = ComfyUIHttpAdapter(base_url=mock_comfy.base_url)
    meta = adapter.render_to_png(
        out_path=tmp_path / "frame.png",
        scene_id="SC_001",
        shot_id="SH_001",
        frame_id="FRM_001",
        prompt="AST_MARA at the vault, front view",
        revision=1,
        model_name="flux-1-schnell",
        reference_image_path=str(ref_png),
        denoise=0.65,
    )
    assert len(mock_comfy.uploads) == 1
    workflow = _last_workflow(mock_comfy)
    assert workflow["12"]["class_type"] == "LoadImage"
    assert workflow["12"]["inputs"]["image"] == "uploaded_ref.png"
    assert workflow["13"]["class_type"] == "VAEEncode"
    assert workflow["3"]["inputs"]["latent_image"] == ["13", 0]
    assert workflow["3"]["inputs"]["denoise"] == 0.65
    assert meta["reference_uploaded"] == "uploaded_ref.png"
    assert meta["live_backend"] is True
    assert (tmp_path / "frame.png").is_file()


def test_sdxl_with_reference_resolves_checkpoint(tmp_path, mock_comfy, ref_png):
    adapter = ComfyUIHttpAdapter(base_url=mock_comfy.base_url)
    meta = adapter.render_to_png(
        out_path=tmp_path / "frame2.png",
        scene_id="SC_001",
        shot_id="SH_002",
        frame_id="FRM_002",
        prompt="wide establishing shot",
        revision=1,
        model_name="sdxl-1.0",
        reference_image_path=str(ref_png),
        denoise=0.6,
    )
    workflow = _last_workflow(mock_comfy)
    assert workflow["4"]["inputs"]["ckpt_name"] == "my_installed_model.safetensors"
    assert workflow["13"]["inputs"]["vae"] == ["4", 2]
    assert workflow["3"]["inputs"]["latent_image"] == ["13", 0]
    assert meta["reference_uploaded"] == "uploaded_ref.png"


def test_flux_without_reference_is_plain_txt2img(tmp_path, mock_comfy):
    adapter = ComfyUIHttpAdapter(base_url=mock_comfy.base_url)
    adapter.render_to_png(
        out_path=tmp_path / "frame3.png",
        scene_id="SC_001",
        shot_id="SH_003",
        frame_id="FRM_003",
        prompt="a lighthouse at dawn",
        revision=1,
        model_name="flux-1-schnell",
    )
    assert mock_comfy.uploads == []
    workflow = _last_workflow(mock_comfy)
    assert "12" not in workflow
    assert workflow["3"]["inputs"]["latent_image"] == ["5", 0]


def test_phase2_direct_without_phase1_calls_comfyui(mock_comfy, monkeypatch):
    """Item 21 + 22: no Phase 1 assets exist; Phase 2 endpoint alone must
    generate frames through ComfyUI (Studio's default flux/comfyui)."""
    from fastapi.testclient import TestClient

    from previs.api.app import app

    monkeypatch.setenv("COMFYUI_URL", mock_comfy.base_url)
    monkeypatch.setenv("PREVIS_COMFYUI_URL", mock_comfy.base_url)
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)

    script = (
        "INT. ABANDONED SERVER VAULT - NIGHT\n"
        "Mara grabs the gold neural drive as sparks fall.\n"
        "MARA\n"
        "Almost there.\n"
    )
    with TestClient(app) as client:
        res = client.post(
            "/runs/direct_phase2_run/agent/run",
            json={
                "project_id": "proj_test",
                "screenplay_text": script,
                "model_name": "flux-1-schnell",
                "image_backend": "comfyui",
                "default_frame_count": 1,
                "max_steps": 20,
                "max_budget_usd": 5.0,
            },
        )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["final_status"] == "completed", data
    assert mock_comfy.prompts, "Phase 2 never called ComfyUI /prompt"
    workflow = _last_workflow(mock_comfy)
    assert workflow["4"]["class_type"] == "UnetLoaderGGUF"  # flux graph
