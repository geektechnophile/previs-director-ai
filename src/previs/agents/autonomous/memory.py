from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class AgentMemory:
    """Two-tier memory: in-memory working state + persistent JSON episodic log."""

    def __init__(self, run_id: str, base_dir: str | None = None) -> None:
        if base_dir is None:
            from previs.config.runtime_paths import get_runtime_paths

            base_dir = str(get_runtime_paths().root)
        self.run_id = run_id
        self.working: dict[str, Any] = {}
        self.store_path = Path(base_dir) / run_id / "autonomous" / "episodic_memory.json"
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        self.episodes: list[dict[str, Any]] = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if self.store_path.exists():
            try:
                return json.loads(self.store_path.read_text(encoding="utf-8"))
            except Exception:
                return []
        return []

    def record(self, step: str, tool: str, status: str, result: dict[str, Any], note: str = "") -> None:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "step": step,
            "tool": tool,
            "status": status,
            "note": note,
            "result": result,
        }
        self.episodes.append(entry)
        self.working[step] = result
        self.store_path.write_text(json.dumps(self.episodes, indent=2), encoding="utf-8")

    def failures_for(self, step: str) -> int:
        return sum(1 for e in self.episodes if e["step"] == step and e["status"] != "ok")
