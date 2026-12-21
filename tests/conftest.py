"""Shared fixtures: every test gets an isolated artifact dir, persistence
store, event bus and telemetry collector, plus deterministic (offline)
backend selection."""

from __future__ import annotations

from pathlib import Path

import pytest

from previs.agents import events as events_module
from previs.agents import health as health_module
from previs.flow_adapters.registry import reset_persistence_adapter
from previs.messaging.bus import reset_event_bus
from previs.services import artifact_store


@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Artifacts go to a tmp dir instead of ./.previs_state
    monkeypatch.setattr(artifact_store, "BASE_DATA_DIR", tmp_path / "runs")
    monkeypatch.setattr(health_module, "BASE_DATA_DIR", tmp_path / "runs")

    # Fresh in-memory persistence + event bus + telemetry collector per test
    monkeypatch.setenv("PREVIS_PERSISTENCE_BACKEND", "memory")
    reset_persistence_adapter()
    reset_event_bus()
    monkeypatch.setattr(events_module, "_COLLECTOR", None)

    # Deterministic, offline backends: placeholder renderer, no Ollama LLM
    monkeypatch.setenv("PREVIS_IMAGE_BACKEND", "local_placeholder")
    monkeypatch.setenv("PREVIS_STRICT_BACKEND", "false")
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.delenv("ENABLE_IPADAPTER", raising=False)

    yield

    reset_persistence_adapter()
    reset_event_bus()
    monkeypatch.setattr(events_module, "_COLLECTOR", None)
