import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  approveAllAssets,
  approveAsset,
  approveShot,
  extractAndGenerate,
  getAgentState,
  getAssets,
  getHealth,
  regenerateAsset,
  regenerateShot,
  resetAgent,
  runAgent,
} from "./api/client";
import { AdapterChips } from "./components/AdapterChips";
import { AgentLogsPanel } from "./components/AgentLogsPanel";
import { AssetBiblePanel } from "./components/AssetBiblePanel";
import { FramesGrid } from "./components/FramesGrid";
import { GenieHome, type StudioView } from "./components/GenieHome";
import { GenieLamp } from "./components/GenieLamp";
import { ImageHoverPreview } from "./components/ImageHoverPreview";
import { MetricsBar } from "./components/MetricsBar";
import { ScriptDock } from "./components/ScriptDock";
import { StagesInspector } from "./components/StagesInspector";
import { SysHud } from "./components/SysHud";
import { SAMPLE_SCRIPT } from "./constants";
import { formatDuration, usePolling } from "./hooks/usePolling";
import type {
  AgentState,
  AssetBible,
  Controls,
  HealthResponse,
} from "./types";

const IDLE_METRICS: AgentState = {
  status: "idle",
  step_count: 0,
  max_steps: 0,
  scenes_count: 0,
  frames_count: 0,
  spent_budget_usd: 0,
  animatic_ready: false,
  history: [],
};

function detailOf(e: unknown, fallback: string): string {
  if (e instanceof ApiError) {
    const d = e.data as { detail?: unknown } | null;
    return d && typeof d === "object" && d.detail != null ? String(d.detail) : fallback;
  }
  return e instanceof Error ? e.message : fallback;
}

/**
 * Previs Studio — one-page dynamic rendering.
 *
 * On open, the animated genie lamp appears and offers two generation
 * blocks (Masters / Storyboard). Selecting one reveals its block on the
 * same page; inside each block, options appear one by one in workflow
 * order. All agent behaviour is unchanged — this is presentation only,
 * driven by the same REST contracts as before.
 */
export default function App() {
  const [view, setView] = useState<StudioView>("home");
  const [controls, setControls] = useState<Controls>({
    runId: "run_phase1_001",
    projectId: "proj_live",
    maxSteps: 45,
    maxBudget: 2.0,
    imageStyle: "sketch_line_drawing",
    modelName: "flux-1-schnell",
    imageBackend: "comfyui",
    autoPoll: true,
  });
  const [screenplay, setScreenplay] = useState(SAMPLE_SCRIPT);
  const [statusMsg, setStatusMsg] = useState("");
  const [bible, setBible] = useState<AssetBible | null>(null);
  const [agentState, setAgentState] = useState<AgentState | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [view]);

  const patchControls = useCallback((patch: Partial<Controls>) => {
    setControls((c) => ({ ...c, ...patch }));
  }, []);

  const refreshAll = useCallback(async () => {
    const runId = controls.runId.trim();
    if (!runId) return;
    try {
      setBible(await getAssets(runId));
    } catch {
      setBible(null);
    }
    try {
      setAgentState(await getAgentState(runId));
    } catch {
      // No agent run yet for this run id (404) — keep previous metrics.
    }
  }, [controls.runId]);

  const refreshAdapters = useCallback(async () => {
    try {
      setHealth(await getHealth());
      setHealthError(null);
    } catch (e) {
      setHealthError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  usePolling(refreshAll, 1500, controls.autoPoll);
  usePolling(refreshAdapters, 15000, true);

  async function withTimer(
    label: string,
    work: (elapsedMs: () => number) => Promise<string>,
  ): Promise<void> {
    const t0 = performance.now();
    const elapsed = () => performance.now() - t0;
    setStatusMsg(`${label}... (0.0s)`);
    const iv = window.setInterval(() => {
      setStatusMsg(`${label}... (${formatDuration(elapsed())})`);
    }, 500);
    try {
      const finalText = await work(elapsed);
      window.clearInterval(iv);
      setStatusMsg(finalText);
    } catch (e) {
      window.clearInterval(iv);
      setStatusMsg(`${label} FAILED: ${detailOf(e, "unknown error")}`);
    }
  }

  const runId = () => controls.runId.trim();
  const renderBody = () => ({
    image_style: controls.imageStyle,
    model_name: controls.modelName,
    image_backend: controls.imageBackend,
  });

  async function handleRunPhase1() {
    await withTimer("Phase 1: Extracting assets & generating master sheets", async () => {
      try {
        const data = await extractAndGenerate(runId(), {
          project_id: controls.projectId.trim(),
          screenplay_text: screenplay,
          ...renderBody(),
          generate_sheets: true,
        });
        setBible(data);
        return `Phase 1 done: ${data.assets?.length || 0} master sheets ready for HITL approval.`;
      } catch (e) {
        if (e instanceof ApiError) {
          const d = e.data as AssetBible | null;
          if (d && Array.isArray(d.assets)) setBible(d);
          return `Phase 1 FAILED (${e.status}): ${detailOf(e, "image backend unavailable")}. Make sure ComfyUI is running and COMFYUI_URL points at it, or choose the Placeholder backend.`;
        }
        throw e;
      }
    });
  }

  async function handleApproveAsset(assetId: string) {
    try {
      await approveAsset(runId(), assetId);
    } catch {
      // Refresh below shows the actual state.
    }
    await refreshAll();
    setStatusMsg(`${assetId} approved`);
  }

  async function handleRegenAsset(assetId: string, note: string) {
    await withTimer(`Regenerating ${assetId}`, async (elapsed) => {
      try {
        await regenerateAsset(runId(), assetId, { reviewer_note: note, ...renderBody() });
        await refreshAll();
        return `${assetId} regenerated in ${formatDuration(elapsed())}`;
      } catch (e) {
        await refreshAll();
        if (e instanceof ApiError) {
          return `Regeneration FAILED (${e.status}): ${detailOf(e, "image backend unavailable")}`;
        }
        throw e;
      }
    });
  }

  async function handleApproveAll() {
    try {
      await approveAllAssets(runId());
    } catch {
      // Refresh below surfaces the actual state.
    }
    await refreshAll();
    setStatusMsg("All master sheets approved — ready for Phase 2!");
  }

  async function handleStartRun() {
    setStatusMsg("Phase 2: Running continuity storyboard loop...");
    window.setTimeout(() => void refreshAll(), 300);
    try {
      const data = await runAgent(runId(), {
        project_id: controls.projectId.trim(),
        screenplay_text: screenplay,
        max_steps: controls.maxSteps || 45,
        max_budget_usd: controls.maxBudget || 2.0,
        ...renderBody(),
      });
      if (data.final_status === "backend_unavailable") {
        const errTxt =
          data.state?.last_error ||
          data.last_error ||
          "Requested image backend (ComfyUI) is unreachable";
        setStatusMsg(`Phase 2 stopped — image backend unavailable: ${errTxt}`);
      } else {
        setStatusMsg(`Phase 2 finished: ${data.final_status} (${data.steps_executed} steps)`);
      }
    } catch (e) {
      setStatusMsg(`Phase 2 FAILED: ${detailOf(e, "unknown error")}`);
    }
    await refreshAll();
  }

  async function handleResetRun() {
    try {
      await resetAgent(runId());
    } catch {
      // Still clear the local view; the next poll reconciles with the server.
    }
    setAgentState(IDLE_METRICS);
    setStatusMsg(`Reset Phase 2 for ${runId()}`);
  }

  async function handleRegenShot(shotId: string, note: string) {
    await withTimer(`Regenerating shot ${shotId}`, async (elapsed) => {
      try {
        await regenerateShot(runId(), shotId, { reviewer_note: note, ...renderBody() });
        await refreshAll();
        return `Shot ${shotId} regenerated in ${formatDuration(elapsed())}`;
      } catch (e) {
        if (e instanceof ApiError) {
          return `Shot regeneration FAILED (${e.status}): ${detailOf(e, "image backend unavailable")}`;
        }
        throw e;
      }
    });
  }

  async function handleApproveShot(shotId: string) {
    try {
      await approveShot(runId(), shotId);
      setStatusMsg(`Shot ${shotId} approved`);
    } catch (e) {
      setStatusMsg(`Shot approval FAILED: ${detailOf(e, "unknown error")}`);
    }
    await refreshAll();
  }

  function loadSample() {
    setScreenplay(SAMPLE_SCRIPT);
    setStatusMsg("Sample screenplay loaded.");
  }

  const status = agentState?.status || "";
  const badgeText = status === "running" ? "Running Live" : status || "Idle";
  const badgeClass =
    status === "running" || status === "completed"
      ? "badge live"
      : status === "failed"
        ? "badge err"
        : "badge";
  const history = agentState?.history || [];
  const bibleApproved = bible?.phase_status === "approved";

  const scriptDock = (
    <ScriptDock
      controls={controls}
      onChange={patchControls}
      screenplay={screenplay}
      onScreenplay={setScreenplay}
      onLoadSample={loadSample}
    />
  );

  return (
    <>
      <SysHud />
      <ImageHoverPreview />
      <header>
        <h1>Previs Studio — Phase 1 Asset Bible (HITL) &amp; Phase 2 Continuity Agent</h1>
        <span className="header-right">
          {view !== "home" && (
            <button
              type="button"
              className="genie-mini"
              onClick={() => setView("home")}
              title="Back to the genie — choose a generation block"
              aria-label="Back to genie home"
            >
              <GenieLamp />
            </button>
          )}
          <span className={badgeClass}>{badgeText}</span>
        </span>
      </header>

      <div className="container">
        <AdapterChips health={health} error={healthError} />

        {view === "home" && <GenieHome onSelect={setView} />}

        {view === "masters" && (
          <section className="genie-section">
            <div className="section-head reveal-in">
              <h2>🖼️ Masters — Master Sheet Generation</h2>
              <button type="button" className="btn-secondary" onClick={() => setView("home")}>
                ← Genie
              </button>
            </div>
            <div className="reveal-in" style={{ animationDelay: "80ms" }}>
              {scriptDock}
            </div>
            <div className="btn-row reveal-in" style={{ animationDelay: "200ms" }}>
              <button className="btn-phase1" onClick={() => void handleRunPhase1()}>
                Phase 1: Extract &amp; Generate Master Sheets
              </button>
              <button className="btn-approve" onClick={() => void handleApproveAll()}>
                Approve All Master Sheets
              </button>
              <span className="status-msg">{statusMsg}</span>
            </div>
            <div className="reveal-in" style={{ animationDelay: "320ms" }}>
              <AssetBiblePanel
                bible={bible}
                onApprove={(id) => void handleApproveAsset(id)}
                onRegen={(id, note) => void handleRegenAsset(id, note)}
              />
            </div>
            {bibleApproved && (
              <div className="ready-strip card-enter">
                <span>✓ All master sheets approved — ready for Phase 2!</span>
                <button type="button" className="btn-primary" onClick={() => setView("storyboard")}>
                  🎞️ Storyboard →
                </button>
              </div>
            )}
          </section>
        )}

        {view === "storyboard" && (
          <section className="genie-section">
            <div className="section-head reveal-in">
              <h2>🎞️ Storyboard — Storyboard Generation</h2>
              <button type="button" className="btn-secondary" onClick={() => setView("home")}>
                ← Genie
              </button>
            </div>
            <div className="reveal-in" style={{ animationDelay: "80ms" }}>
              {scriptDock}
            </div>
            <div className="btn-row reveal-in" style={{ animationDelay: "200ms" }}>
              <button className="btn-primary" onClick={() => void handleStartRun()}>
                Phase 2: Run Continuity Storyboard
              </button>
              <button className="btn-secondary" onClick={() => void refreshAll()}>
                Refresh All
              </button>
              <button className="btn-danger" onClick={() => void handleResetRun()}>
                Reset Phase 2 Run
              </button>
              <span className="status-msg">{statusMsg}</span>
            </div>
            <div className="reveal-in" style={{ animationDelay: "320ms" }}>
              <MetricsBar state={agentState} />
            </div>
            <div className="reveal-in" style={{ animationDelay: "440ms" }}>
              <AgentLogsPanel history={history} />
            </div>
            <div className="reveal-in" style={{ animationDelay: "560ms" }}>
              <FramesGrid
                history={history}
                onRegenShot={(shotId, note) => void handleRegenShot(shotId, note)}
                onApproveShot={(shotId) => void handleApproveShot(shotId)}
              />
            </div>
            <div className="reveal-in" style={{ animationDelay: "680ms" }}>
              <StagesInspector mainRunId={controls.runId} />
            </div>
          </section>
        )}
      </div>
    </>
  );
}
