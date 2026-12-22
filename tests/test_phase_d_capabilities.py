"""Phase D capability upgrades (Prototype Value roadmap):

- D3 kafka: relay implemented when a broker is configured (bundled
  Redpanda in docker-compose) and kafka-python is importable.
- D1 comfyui: implemented when COMFYUI_URL is configured (bundled gpu
  compose profile); adapter_required otherwise.
- D2 image_to_3d: local TripoSR adapter (in-process) when the runtime
  is installed; HTTP service else; labelled proxy_box fallback always.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from previs.config.settings import settings
from previs.services.capabilities import build_capability_report


def _status(cap_id: str) -> str:
    report = build_capability_report()
    return {c["id"]: c["status"] for c in report["capabilities"]}[cap_id]


def _can_import(name: str) -> bool:
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


# --- D3 Kafka --------------------------------------------------------------

def test_kafka_status_follows_broker_configuration(monkeypatch):
    monkeypatch.delenv("KAFKA_BOOTSTRAP_SERVERS", raising=False)
    monkeypatch.setattr(settings, "kafka_bootstrap_servers", "")
    assert _status("kafka_event_streaming") == "adapter_required"

    monkeypatch.setattr(settings, "kafka_bootstrap_servers", "redpanda:9092")
    expected = "implemented" if _can_import("kafka") else "adapter_required"
    assert _status("kafka_event_streaming") == expected


# --- D1 ComfyUI --------------------------------------------------------------

def test_comfyui_status_follows_configuration(monkeypatch):
    import previs.services.capabilities as caps

    monkeypatch.setattr(caps, "_comfyui_reachable", lambda: False)
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    assert _status("image_generation_comfyui") == "adapter_required"

    # Configured (compose always sets COMFYUI_URL) but no server answering
    # must NOT claim implemented — Phase 2 would fail backend_unavailable
    # while the badge says ready.
    monkeypatch.setenv("COMFYUI_URL", "http://comfyui:8188")
    assert _status("image_generation_comfyui") == "adapter_required"

    monkeypatch.setattr(caps, "_comfyui_reachable", lambda: True)
    assert _status("image_generation_comfyui") == "implemented"


# --- D2 image-to-3D (local TripoSR) ------------------------------------------

def _existing_source_image(tmp_path) -> Path:
    from PIL import Image

    p = tmp_path / "front_master.png"
    Image.new("RGB", (32, 32), (120, 80, 200)).save(p, "PNG")
    return p


def test_local_triposr_adapter_uses_injected_renderer(tmp_path):
    """Glue test: injected renderer -> GLB bytes; real runtime untouched."""
    from previs.model_adapters.image3d import LocalTripoSRAdapter, _triposr_available

    src = _existing_source_image(tmp_path)
    glb = b"glTF\x02\x00fake"
    calls: list[tuple] = []

    def fake_renderer(image_path, scale_m):
        calls.append((image_path, scale_m))
        return glb

    adapter = LocalTripoSRAdapter(renderer=fake_renderer)
    assert adapter.configured
    assert adapter.generate_glb_bytes(src, scale_m=2.0) == glb
    assert calls and calls[0][1] == 2.0

    # Without renderer and without the runtime: honest unavailable error.
    if not _triposr_available():
        bare = LocalTripoSRAdapter()
        assert not bare.configured
        with pytest.raises(Exception) as excinfo:
            bare.generate_glb_bytes(src, scale_m=1.0)
        assert "TripoSR runtime not installed" in str(excinfo.value)


def test_image3d_status_follows_configuration(monkeypatch):
    from previs.model_adapters.image3d import _triposr_available

    monkeypatch.delenv("PREVIS_IMAGE3D_URL", raising=False)
    monkeypatch.setattr(settings, "image3d_url", "")
    expected = "implemented" if _triposr_available() else "adapter_required"
    assert _status("image_to_3d") == expected

    monkeypatch.setenv("PREVIS_IMAGE3D_URL", "http://triposr:8000")
    assert _status("image_to_3d") == "implemented"
