import { useMemo, useState } from "react";

import { AGENT_TABS } from "../constants";
import type { StepRecord } from "../types";

/** Classifies a history step into log-tab tags (legacy classifyStep parity). */
export function classifyStep(step: StepRecord): string[] {
  const tool =
    (step.decision?.action?.tool_name as string | undefined) || "";
  const out = step.tool_output || {};
  const tags: string[] = ["all", "planner"];
  if (tool === "plan_scenes_and_shots" || tool === "parse_screenplay") tags.push("parser");
  if (tool === "generate_or_regen_frame") tags.push("renderer");
  if (out && out.critic) tags.push("critic");
  if (tool === "lock_scene_continuity" || step.observation_summary?.continuity_audit) {
    tags.push("continuity");
  }
  if (tool === "build_animatic_manifest") tags.push("manifest");
  return tags;
}

async function copyText(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // Clipboard can be unavailable (permissions/insecure context); ignore.
  }
}

/** Agent log tabs + panel with per-entry copy (legacy parity). */
export function AgentLogsPanel({ history }: { history: StepRecord[] }) {
  const [activeTab, setActiveTab] = useState<string>("all");

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    AGENT_TABS.forEach((a) => {
      c[a.id] = 0;
    });
    (history || []).forEach((s) => classifyStep(s).forEach((t) => {
      c[t] = (c[t] || 0) + 1;
    }));
    return c;
  }, [history]);

  const filtered = useMemo(
    () => (history || []).filter((s) => classifyStep(s).includes(activeTab)),
    [history, activeTab],
  );

  return (
    <>
      <div className="tabs">
        {AGENT_TABS.map((a) => (
          <button
            key={a.id}
            className={`tab${activeTab === a.id ? " active" : ""}`}
            onClick={() => setActiveTab(a.id)}
          >
            {a.label}
            <span className="count">{counts[a.id] || 0}</span>
          </button>
        ))}
      </div>
      <div className="log-toolbar">
        <button
          className="btn-secondary"
          onClick={() => void copyText(JSON.stringify(filtered, null, 2))}
        >
          Copy Active Tab Logs
        </button>
      </div>
      <div className="log-panel">
        {filtered.length ? (
          filtered
            .slice()
            .reverse()
            .map((s) => {
              const tool =
                s.decision?.action?.tool_name || s.decision?.status || "decision";
              const latency =
                s.tool_output?.latency_ms != null ? `${s.tool_output.latency_ms} ms` : "—";
              const cost =
                s.cost_delta_usd != null ? `$${Number(s.cost_delta_usd).toFixed(4)}` : "$0";
              const criticOk = s.tool_output?.critic ? s.tool_output.critic.passed : true;
              return (
                <div key={s.step_number} className={`log-entry ${criticOk ? "ok" : "warn"}`}>
                  <div className="log-head">
                    <span>
                      Step #{s.step_number} · [{String(s.phase).toUpperCase()}] · {tool}
                    </span>
                    <span>
                      {latency} · {cost}{" "}
                      <button
                        className="btn-secondary log-copy-btn"
                        onClick={() => void copyText(JSON.stringify(s, null, 2))}
                      >
                        Copy
                      </button>
                    </span>
                  </div>
                  <div className="log-reason">{s.decision?.reason || ""}</div>
                  <pre>{JSON.stringify(s.tool_output || {}, null, 2)}</pre>
                </div>
              );
            })
        ) : (
          <div className="muted-note">
            No log entries yet for <b>{activeTab}</b>.
          </div>
        )}
      </div>
    </>
  );
}
