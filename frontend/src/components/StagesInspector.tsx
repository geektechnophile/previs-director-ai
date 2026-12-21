import { useMemo, useState } from "react";

import { ApiError, getAgentState } from "../api/client";
import { STAGE_DEFS } from "../constants";
import type { AgentState, StepRecord } from "../types";

interface PlannedShot {
  scene_id?: string;
  shot_id?: string;
  frame_id?: string;
  heading?: string;
  action_text?: string;
  compiled_prompt?: string;
  [key: string]: unknown;
}

function plannedShotsOf(history: StepRecord[]): PlannedShot[] {
  for (let i = history.length - 1; i >= 0; i--) {
    const ps = history[i]?.observation_summary?.planned_shots as PlannedShot[] | undefined;
    if (ps && ps.length) return ps;
  }
  return [];
}

function Badge({ kind, children }: { kind: "ok" | "warn" | "err"; children: React.ReactNode }) {
  return <span className={`stg-badge stg-${kind}`}>{children}</span>;
}

function JsonPre({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value ?? {}, null, 2)}</pre>;
}

/**
 * Per-agent stage inspector (formerly /studio/stages, merged into the main
 * Studio page). Loads an AgentRunState by run id and renders the six stage
 * tabs from its history. Ported 1:1 from the legacy stg* renderers.
 */
export function StagesInspector({ mainRunId }: { mainRunId: string }) {
  const [runIdInput, setRunIdInput] = useState(mainRunId);
  const [statusText, setStatusText] = useState("");
  const [errorText, setErrorText] = useState<string | null>(null);
  const [state, setState] = useState<AgentState | null>(null);
  const [activeMain, setActiveMain] = useState("orchestrator");
  const [activeSub, setActiveSub] = useState("summary");

  const history = useMemo(() => state?.history || [], [state]);
  const plannedShots = useMemo(() => plannedShotsOf(history), [history]);
  const frameSteps = useMemo(
    () =>
      history.filter(
        (h) => h.decision?.action?.tool_name === "generate_or_regen_frame" && h.tool_output?.frame_id,
      ),
    [history],
  );
  const lockSteps = useMemo(
    () => history.filter((h) => h.decision?.action?.tool_name === "lock_scene_continuity"),
    [history],
  );
  const animStep = useMemo(
    () => history.find((h) => h.decision?.action?.tool_name === "build_animatic_manifest"),
    [history],
  );

  async function loadRun(overrideId?: string) {
    // Merged-page behaviour (stgSyncRunId): the inspector follows the main
    // Run ID unless the user edited the inspector field manually.
    const runId = (overrideId ?? runIdInput ?? mainRunId ?? "").trim();
    if (!runId) return;
    if (overrideId) setRunIdInput(runId);
    setStatusText("Loading...");
    setErrorText(null);
    try {
      const data = await getAgentState(runId);
      const st = (data.state as AgentState | undefined) || data;
      setState(st);
      setStatusText(`Loaded ${runId} — status: ${st.status || "ok"}`);
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : String(e);
      setStatusText(`Error: ${msg}`);
      setErrorText(msg);
      setState(null);
    }
  }

  function selectMain(id: string) {
    setActiveMain(id);
    setActiveSub(STAGE_DEFS.find((t) => t.id === id)?.subs[0]?.id || "summary");
  }

  function renderContent(): React.ReactNode {
    if (errorText !== null && !state) {
      return (
        <div className="stg-empty">
          Could not load run <b>{runIdInput}</b> ({errorText}).
        </div>
      );
    }
    if (!state) {
      return (
        <div className="stg-empty">
          Enter a Run ID and click <b>Load Run Stages</b>.
        </div>
      );
    }
    const st = state;

    if (activeMain === "orchestrator") {
      if (activeSub === "summary") {
        return (
          <>
            <div className="stg-kpis">
              <div className="stg-kpi"><div className="stg-label">Status</div><div className="stg-val">{st.status}</div></div>
              <div className="stg-kpi"><div className="stg-label">Steps</div><div className="stg-val">{st.step_count} / {st.max_steps}</div></div>
              <div className="stg-kpi"><div className="stg-label">Scenes</div><div className="stg-val">{st.scenes_count}</div></div>
              <div className="stg-kpi"><div className="stg-label">Frames</div><div className="stg-val">{st.frames_count}</div></div>
              <div className="stg-kpi"><div className="stg-label">Spent USD</div><div className="stg-val">${Number(st.spent_budget_usd || 0).toFixed(4)}</div></div>
              <div className="stg-kpi"><div className="stg-label">Animatic Ready</div><div className="stg-val">{st.animatic_ready ? "YES" : "NO"}</div></div>
            </div>
            <div className="stg-card"><b>Goal:</b> {st.goal || ""}</div>
          </>
        );
      }
      if (activeSub === "governance") {
        return (
          <table>
            <thead>
              <tr><th>Guardrail</th><th>Configured</th><th>Current</th><th>State</th></tr>
            </thead>
            <tbody>
              <tr><td>max_steps</td><td>{st.max_steps}</td><td>{st.step_count}</td><td><Badge kind="ok">OK</Badge></td></tr>
              <tr><td>max_budget_usd</td><td>${st.max_budget_usd}</td><td>${Number(st.spent_budget_usd || 0).toFixed(4)}</td><td><Badge kind="ok">OK</Badge></td></tr>
              <tr>
                <td>no_progress_streak</td><td>&lt; 3</td><td>{st.no_progress_streak}</td>
                <td><Badge kind={st.no_progress_streak && st.no_progress_streak > 0 ? "warn" : "ok"}>{st.no_progress_streak && st.no_progress_streak > 0 ? "WATCH" : "CLEAR"}</Badge></td>
              </tr>
              <tr><td>last_state_fingerprint</td><td colSpan={2}><code>{st.last_state_fingerprint || ""}</code></td><td><Badge kind="ok">TRACKED</Badge></td></tr>
              <tr><td>last_error</td><td colSpan={3}>{st.last_error || "None"}</td></tr>
            </tbody>
          </table>
        );
      }
      return <JsonPre value={st} />;
    }

    if (activeMain === "planner") {
      if (activeSub === "decisions") {
        return (
          <table>
            <thead><tr><th>Step</th><th>Status</th><th>Chosen Tool</th><th>Confidence</th><th>Reason</th></tr></thead>
            <tbody>
              {history.map((h) => (
                <tr key={h.step_number}>
                  <td>{h.step_number}</td>
                  <td><Badge kind={h.decision?.status === "finish" ? "ok" : "warn"}>{h.decision?.status}</Badge></td>
                  <td><code>{h.decision?.action?.tool_name || "—"}</code></td>
                  <td>{h.decision?.confidence ?? "—"}</td>
                  <td>{h.decision?.reason || ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        );
      }
      return (
        <table>
          <thead><tr><th>Step</th><th>Tool</th><th>Arguments</th><th>Rationale</th></tr></thead>
          <tbody>
            {history
              .filter((h) => h.decision?.action)
              .map((h) => (
                <tr key={h.step_number}>
                  <td>{h.step_number}</td>
                  <td><code>{h.decision?.action?.tool_name}</code></td>
                  <td><pre className="stg-mini-pre">{JSON.stringify(h.decision?.action?.arguments, null, 2)}</pre></td>
                  <td>{h.decision?.action?.rationale || ""}</td>
                </tr>
              ))}
          </tbody>
        </table>
      );
    }

    if (activeMain === "parser") {
      if (activeSub === "scenes") {
        const grouped: Record<string, { heading?: string; shots: PlannedShot[] }> = {};
        plannedShots.forEach((ps) => {
          const sid = ps.scene_id || "";
          grouped[sid] = grouped[sid] || { heading: ps.heading, shots: [] };
          grouped[sid].shots.push(ps);
        });
        const entries = Object.entries(grouped);
        if (!entries.length) return <div className="stg-empty">No parsed scenes found.</div>;
        return (
          <>
            {entries.map(([sid, info]) => (
              <div key={sid} className="stg-card stg-scene-card">
                <div className="stg-scene-head">
                  <b>{sid}</b> — {info.heading} <Badge kind="ok">{info.shots.length} shots</Badge>
                </div>
                {info.shots.map((sh, i) => (
                  <div key={i} className="stg-shot-line">
                    <code>{sh.shot_id} / {sh.frame_id}</code> — {sh.action_text}
                  </div>
                ))}
              </div>
            ))}
          </>
        );
      }
      return (
        <table>
          <thead><tr><th>Scene / Shot</th><th>Frame</th><th>Compiled Prompt</th></tr></thead>
          <tbody>
            {plannedShots.map((sh, i) => (
              <tr key={i}>
                <td><code>{sh.scene_id} / {sh.shot_id}</code></td>
                <td><code>{sh.frame_id}</code></td>
                <td>{sh.compiled_prompt}</td>
              </tr>
            ))}
          </tbody>
        </table>
      );
    }

    if (activeMain === "render") {
      if (activeSub === "gallery") {
        return (
          <div className="stg-grid">
            {frameSteps.map((h) => {
              const o = h.tool_output || {};
              return (
                <div key={h.step_number} className="stg-card">
                  {o.image_url ? <img src={o.image_url} alt={o.frame_id} loading="lazy" /> : null}
                  <div>
                    <b>{o.scene_id} / {o.frame_id}</b>{" "}
                    <Badge kind={o.critic?.passed ? "ok" : "err"}>{o.critic?.passed ? "PASSED" : "FLAGGED"}</Badge>
                  </div>
                  <div className="stg-card-sub">
                    {String(o.render_meta?.adapter || "")} · {String(o.render_meta?.model_id || "")}
                  </div>
                  <div className="stg-card-sub">{String(o.prompt || "").slice(0, 120)}</div>
                </div>
              );
            })}
          </div>
        );
      }
      if (activeSub === "critic") {
        return (
          <table>
            <thead><tr><th>Frame</th><th>Score</th><th>Pass</th><th>Bytes</th><th>Method</th><th>Defect</th></tr></thead>
            <tbody>
              {frameSteps.map((h) => {
                const c = h.tool_output?.critic || {};
                return (
                  <tr key={h.step_number}>
                    <td><code>{h.tool_output?.frame_id}</code></td>
                    <td><b>{c.score ?? "—"}</b></td>
                    <td><Badge kind={c.passed ? "ok" : "err"}>{c.passed ? "PASS" : "FAIL"}</Badge></td>
                    <td>{c.byte_size ?? 0}</td>
                    <td><code>{String(c.method || "")}</code></td>
                    <td>{String(c.defect_reason || "—")}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        );
      }
      return (
        <table>
          <thead><tr><th>Frame</th><th>Adapter</th><th>Model</th><th>Live Backend</th><th>Latency (ms)</th></tr></thead>
          <tbody>
            {frameSteps.map((h) => {
              const m = h.tool_output?.render_meta || {};
              return (
                <tr key={h.step_number}>
                  <td><code>{h.tool_output?.frame_id}</code></td>
                  <td><code>{String(m.adapter || "")}</code></td>
                  <td><code>{String(m.model_id || "")}</code></td>
                  <td><Badge kind={m.live_backend ? "ok" : "warn"}>{m.live_backend ? "LIVE GPU" : "FALLBACK"}</Badge></td>
                  <td>{h.tool_output?.latency_ms ?? "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      );
    }

    if (activeMain === "continuity") {
      if (activeSub === "locks") {
        return (
          <table>
            <thead><tr><th>Step</th><th>Scene ID</th><th>Locked</th><th>Latency (ms)</th></tr></thead>
            <tbody>
              {lockSteps.map((h) => (
                <tr key={h.step_number}>
                  <td>{h.step_number}</td>
                  <td><code>{String(h.tool_output?.scene_id || "")}</code></td>
                  <td><Badge kind="ok">{h.tool_output?.locked ? "LOCKED" : "OPEN"}</Badge></td>
                  <td>{h.tool_output?.latency_ms ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        );
      }
      const lastAudit = history[history.length - 1]?.observation_summary?.continuity_audit || {};
      return <JsonPre value={lastAudit} />;
    }

    // animatic
    if (activeSub === "manifest") {
      return animStep ? (
        <JsonPre value={animStep.tool_output} />
      ) : (
        <div className="stg-empty">Animatic manifest not built yet.</div>
      );
    }
    return (
      <table>
        <thead><tr><th>Step</th><th>Tool</th><th>Latency (ms)</th><th>Cost (USD)</th><th>Timestamp</th></tr></thead>
        <tbody>
          {history.map((h) => (
            <tr key={h.step_number}>
              <td>{h.step_number}</td>
              <td><code>{h.decision?.action?.tool_name || "finish"}</code></td>
              <td>{h.tool_output?.latency_ms ?? 0}</td>
              <td>${Number(h.cost_delta_usd || 0).toFixed(4)}</td>
              <td className="stg-ts">{h.timestamp_utc}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  const cur = STAGE_DEFS.find((t) => t.id === activeMain);

  return (
    <section>
      <h2 className="stages-heading">Stage outputs (inspector)</h2>
      <div className="stg-subtitle">
        Per-agent stage inspection for the current run — merged from the former /studio/stages page
        (that URL still works standalone).
      </div>
      <div className="stg-bar">
        <input
          aria-label="Stages run ID"
          value={runIdInput}
          placeholder="Enter run_id (e.g. run_live_001)"
          onChange={(e) => setRunIdInput(e.target.value)}
        />
        <button onClick={() => void loadRun()}>Load Run Stages</button>
        <button className="btn-secondary" onClick={() => void loadRun(mainRunId)}>
          Sync Main Run
        </button>
        <span className="stg-status">{statusText}</span>
      </div>
      <div className="stg-tabs">
        {STAGE_DEFS.map((t) => (
          <div
            key={t.id}
            className={`stg-tab${t.id === activeMain ? " active" : ""}`}
            onClick={() => selectMain(t.id)}
          >
            {t.label}
          </div>
        ))}
      </div>
      <div className="stg-subtabs">
        {(cur?.subs || []).map((st) => (
          <div
            key={st.id}
            className={`stg-subtab${st.id === activeSub ? " active" : ""}`}
            onClick={() => setActiveSub(st.id)}
          >
            {st.label}
          </div>
        ))}
      </div>
      <div className="stg-panel">{renderContent()}</div>
    </section>
  );
}
