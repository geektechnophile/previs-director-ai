"""Live smoke check (roadmap item 19, optional profile).

Probes the configured external adapters for real (ComfyUI /system_stats +
/object_info, Ollama, image-to-3D) and prints a JSON report.

Exit codes:
- 0: probe completed (and, when REQUIRE_LIVE_COMFYUI=1, ComfyUI answered).
- 1: REQUIRE_LIVE_COMFYUI=1 but ComfyUI is unreachable — the live profile
  was explicitly requested, so silence would be a false pass.

Without REQUIRE_LIVE_COMFYUI this is an informational probe (used by the
opt-in CI live-smoke job, which sets the flag).

Usage:  PREVIS_COMFYUI_URL=http://127.0.0.1:8188 REQUIRE_LIVE_COMFYUI=1 \
            python scripts/live_smoke.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def main() -> int:
    from previs.services.adapter_probes import probe_adapters
    from previs.services.capabilities import probe_comfyui_object_info

    adapters = probe_adapters(force=True)
    comfy_object_info = probe_comfyui_object_info()
    report = {
        "adapters": adapters,
        "comfyui_object_info": comfy_object_info,
        "require_live_comfyui": os.getenv("REQUIRE_LIVE_COMFYUI") == "1",
    }
    print(json.dumps(report, indent=2, default=str))

    comfy = adapters.get("comfyui") or {}
    if report["require_live_comfyui"] and not (comfy.get("reachable") and comfy_object_info.get("reachable")):
        print("LIVE SMOKE FAILED: ComfyUI was required but is unreachable.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
