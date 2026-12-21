from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def isolate_data_root(tmp_path: Path, monkeypatch: Any) -> Path:
    """Give every test its own canonical data root and fresh adapter cache."""

    root = tmp_path / "previs_data"
    monkeypatch.setenv("PREVIS_DATA_DIR", str(root))
    monkeypatch.delenv("LOCAL_DATA_DIR", raising=False)
    monkeypatch.delenv("SQLITE_DB_PATH", raising=False)

    from previs.flow_adapters import registry as flow_registry

    flow_registry._ADAPTER_CACHE.clear()

    try:
        from previs.agents.events import get_agent_telemetry_collector

        collector = get_agent_telemetry_collector()
        collector._by_run.clear()
        collector._subscribed = False
    except Exception:
        pass
    return root
