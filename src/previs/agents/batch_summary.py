from __future__ import annotations

from typing import Any


def classify_batch_outcomes(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Separates batch outcomes instead of counting escalated/exhausted runs as completed."""
    buckets: dict[str, list[Any]] = {
        "completed": [],
        "failed": [],
        "escalated": [],
        "budget_exhausted": [],
        "incomplete": [],
    }
    for r in results:
        status = str(r.get("final_status") or r.get("status") or "incomplete").lower()
        if status == "completed":
            buckets["completed"].append(r.get("run_id"))
        elif status == "failed":
            buckets["failed"].append(r.get("run_id"))
        elif status in {"escalated", "needs_human", "awaiting_approval"}:
            buckets["escalated"].append(r.get("run_id"))
        elif status in {"budget_exhausted", "max_steps_reached", "timed_out"}:
            buckets["budget_exhausted"].append(r.get("run_id"))
        else:
            buckets["incomplete"].append(r.get("run_id"))
    return {
        "total": len(results),
        "counts": {k: len(v) for k, v in buckets.items()},
        "buckets": buckets,
    }
