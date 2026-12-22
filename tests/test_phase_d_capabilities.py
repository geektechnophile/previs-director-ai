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
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    assert _status("image_generation_comfyui") == "adapter_required"

    monkeypatch.setenv("COMFYUI_URL", "http://comfyui:8188")
    assert _status("image_generation_comfyui") == "implemented"
