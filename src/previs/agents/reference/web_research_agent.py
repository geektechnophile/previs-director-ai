from __future__ import annotations

from typing import Any


class WebResearchAgent:
    """Discovery adapter stub for autonomous reference gathering."""

    def discover(self, query: str, max_results: int = 5) -> dict[str, Any]:
        return {
            "stage": "web_research",
            "query": query,
            "max_results": max_results,
            "results": [],
            "executed": False,
            "reason": "Connect live search tool provider to populate results.",
        }
