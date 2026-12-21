#!/usr/bin/env python3
"""Verify documentation claims against the capability registry.

Exits non-zero when README.md advertises phantom features or when
docs/capability-matrix.md disagrees with services.capabilities.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from previs.services.capabilities import verify_claims


def main() -> int:
    result = verify_claims(ROOT)
    print(json.dumps({"ok": result["ok"], "issues": result["issues"], "counts": result["capabilities"]["counts"], "metrics": result.get("metrics", {})}, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
