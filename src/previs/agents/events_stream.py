from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from previs.agents.events import AgentTelemetrySnapshot, get_agent_telemetry_collector


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class FilteredAgentEvent(BaseModel):
    index: int
    topic: str
    timestamp_utc: str
    step: int | None = None
    tool_name: str | None = None
    status: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class AgentEventsQueryReport(BaseModel):
    run_id: str
    total_recorded: int
    matched_count: int
    topic_filter: str | None = None
    min_step: int | None = None
    queried_at_utc: str = Field(default_factory=_utc_now_iso)
    events: list[FilteredAgentEvent] = Field(default_factory=list)


async def query_agent_events(
    run_id: str,
    topic: str | None = None,
    min_step: int | None = None,
    limit: int = 200,
) -> AgentEventsQueryReport | None:
    """Return recorded telemetry events for a run, optionally filtered by topic and min_step."""
    collector = get_agent_telemetry_collector()
    snap: AgentTelemetrySnapshot | None = await collector.get_snapshot(run_id=run_id)
    if snap is None:
        return None

    clean_topic = topic.strip() if isinstance(topic, str) and topic.strip() else None
    safe_limit = max(1, min(1000, int(limit)))
    matched: list[FilteredAgentEvent] = []

    for idx, raw_ev in enumerate(snap.events):
        if not isinstance(raw_ev, dict):
            continue
        ev_topic = str(raw_ev.get("topic") or "agent.event")
        if clean_topic and ev_topic != clean_topic:
            continue

        raw_payload = raw_ev.get("payload")
        payload: dict[str, Any] = raw_payload if isinstance(raw_payload, dict) else {}
        step_val = payload.get("step")
        step_int: int | None = None
        if isinstance(step_val, int):
            step_int = step_val
        elif isinstance(step_val, str) and step_val.isdigit():
            step_int = int(step_val)

        if min_step is not None:
            if step_int is None or step_int < int(min_step):
                continue

        tool_name_raw = payload.get("tool_name") or payload.get("tool")
        status_raw = payload.get("final_status") or payload.get("status")

        matched.append(
            FilteredAgentEvent(
                index=idx,
                topic=ev_topic,
                timestamp_utc=str(raw_ev.get("timestamp_utc") or _utc_now_iso()),
                step=step_int,
                tool_name=str(tool_name_raw) if tool_name_raw else None,
                status=str(status_raw) if status_raw else None,
                payload=dict(payload),
            )
        )
        if len(matched) >= safe_limit:
            break

    return AgentEventsQueryReport(
        run_id=run_id,
        total_recorded=int(snap.events_recorded),
        matched_count=len(matched),
        topic_filter=clean_topic,
        min_step=min_step,
        queried_at_utc=_utc_now_iso(),
        events=matched,
    )