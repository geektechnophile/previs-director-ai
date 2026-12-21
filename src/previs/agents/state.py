from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentAction(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""
    agent: str = ""


class AgentDecision(BaseModel):
    status: Literal["continue", "finish", "escalate", "abort"] = "continue"
    action: AgentAction | None = None
    reason: str = ""
    confidence: float = 0.8
    planner_source: Literal["deterministic", "llm", "deterministic_fallback"] = "deterministic"
    fallback_reason: str | None = None


class AgentStepRecord(BaseModel):
    step_number: int
    timestamp_utc: str = Field(default_factory=utc_now_iso)
    phase: Literal["perceive", "decide", "act", "evaluate"] = "evaluate"
    decision: AgentDecision
    observation_summary: dict[str, Any] = Field(default_factory=dict)
    tool_output: dict[str, Any] = Field(default_factory=dict)
    cost_delta_usd: float = 0.0
    error: str | None = None


class AgentRunState(BaseModel):
    run_id: str
    project_id: str
    goal: str = "Plan, generate, audit continuity, regenerate rejected frames, and build animatic."
    status: Literal[
        "initialized",
        "running",
        "paused",
        "completed",
        "escalated",
        "budget_exhausted",
        "max_steps_reached",
        "failed",
        "backend_unavailable",
    ] = "initialized"
    step_count: int = 0
    max_steps: int = 8
    max_budget_usd: float = 1.0
    spent_budget_usd: float = 0.0
    no_progress_streak: int = 0
    last_state_fingerprint: str = ""
    scenes_count: int = 0
    frames_count: int = 0
    rejected_frames: list[dict[str, Any]] = Field(default_factory=list)
    flagged_frames: list[dict[str, Any]] = Field(default_factory=list)
    unlocked_continuity_scenes: list[str] = Field(default_factory=list)
    # Heuristic continuity ledger (agents/continuity.py): per-entity tracked
    # state (condition/wardrobe/carrying/damage) + detected changes.
    continuity_ledger: dict[str, Any] = Field(default_factory=dict)
    continuity_changes: list[dict[str, Any]] = Field(default_factory=list)
    animatic_ready: bool = False
    last_error: str | None = None
    history: list[AgentStepRecord] = Field(default_factory=list)
    updated_at_utc: str = Field(default_factory=utc_now_iso)


class AgentStepResult(BaseModel):
    run_id: str
    steps_executed: int
    final_status: str
    spent_budget_usd: float
    animatic_ready: bool
    manifest_ready: bool = False
    animatic_media_ready: bool = False
    state: AgentRunState
