import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  ApiError,
  approveAllAssets,
  approveAsset,
  approveShot,
  cancelAgent,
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
import { ConfirmModal } from "./components/ConfirmModal";
import { FramesGrid } from "./components/FramesGrid";
import { GenieHome, type StudioView } from "./components/GenieHome";
import { GenieLamp } from "./components/GenieLamp";
import { ImageHoverPreview } from "./components/ImageHoverPreview";
import { MetricsBar } from "./components/MetricsBar";
import { EmptyState, PanelCard } from "./components/PanelCard";
import { SectionNav, type SectionNavItem } from "./components/SectionNav";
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
type MastersTab = "inputs" | "masters";
type StoryboardTab = "inputs" | "images" | "logs" | "metrics" | "inspector";

/**
 * Enterprise section destinations. Each section renders exactly ONE panel
 * at a time (selected via the sticky SectionNav), so pages stay clean —
 * inputs, generated images, logs, metrics and the stage inspector are
 * navigated to on demand instead of all being stacked on one long page.
 */
export default function App() {
  const [view, setView] = useState<StudioView>("home");
  const [mastersTab, setMastersTab] = useState<MastersTab>("inputs");
  const [storyboardTab, setStoryboardTab] = useState<StoryboardTab>("inputs");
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
  const [phase1Busy, setPhase1Busy] = useState(false);
  const [phase2Busy, setPhase2Busy] = useState(false);
  const [showResetModal, setShowResetModal] = useState(false);
  const phase1AbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [view, mastersTab, storyboardTab]);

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
    const ac = new AbortController();
    phase1AbortRef.current = ac;
    setPhase1Busy(true);
    try {
      await withTimer("Phase 1: Extracting assets & generating master sheets", async () => {
        try {
          const data = await extractAndGenerate(
            runId(),
            {
              project_id: controls.projectId.trim(),
              screenplay_text: screenplay,
              ...renderBody(),
              generate_sheets: true,
            },
            ac.signal,
          );
          setBible(data);
          setMastersTab("masters");
          return `Phase 1 done: ${data.assets?.length || 0} master sheets ready for HITL approval.`;
        } catch (e) {
          if (e instanceof DOMException && e.name === "AbortError") {
            return "Phase 1 stopped by user.";
          }
          if (e instanceof ApiError) {
          const d = e.data as AssetBible | null;
          if (d && Array.isArray(d.assets)) {
            setBible(d);
            if (d.assets.length) setMastersTab("masters");
          }
            return `Phase 1 FAILED (${e.status}): ${detailOf(e, "image backend unavailable")}. Make sure ComfyUI is running and COMFYUI_URL points at it, or choose the Placeholder backend.`;
          }
          throw e;
        }
      });
    } finally {
      setPhase1Busy(false);
      phase1AbortRef.current = null;
    }
  }

  function stopPhase1() {
    phase1AbortRef.current?.abort();
    setStatusMsg("Stopping Phase 1…");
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
    setPhase2Busy(true);
    setStatusMsg("Phase 2: Running continuity storyboard loop...");
    setStoryboardTab("logs");
    window.setTimeout(() => void refreshAll(), 300);
    try {
      const data = await runAgent(runId(), {
        project_id: controls.projectId.trim(),
        screenplay_text: screenplay,
        max_steps: controls.maxSteps || 45,
        max_budget_usd: controls.maxBudget || 2.0,
        ...renderBody(),
      });
      if (data.final_status === "cancelled") {
        setStatusMsg(
          `Phase 2 stopped by user (cancelled after ${data.steps_executed} steps). Press the button again to resume.`,
        );
      } else if (data.final_status === "backend_unavailable") {
        const errTxt =
          data.state?.last_error ||
          data.last_error ||
          "Requested image backend (ComfyUI) is unreachable";
        setStatusMsg(
          `Phase 2 stopped — image backend unavailable: ${errTxt}. ` +
            `Fix: start ComfyUI with \`docker compose --profile gpu up -d\`, add a checkpoint to the comfyui_models volume, ` +
            `or switch Image backend (Run inputs) to Placeholder.`
        );
      } else {
        setStatusMsg(`Phase 2 finished: ${data.final_status} (${data.steps_executed} steps)`);
        setStoryboardTab("images");
      }
    } catch (e) {
      setStatusMsg(`Phase 2 FAILED: ${detailOf(e, "unknown error")}`);
    } finally {
      setPhase2Busy(false);
      await refreshAll();
    }
  }

  async function handleStopRun() {
    try {
      await cancelAgent(runId());
      setStatusMsg("Stop requested — the loop finishes its current step, then stops.");
    } catch (e) {
      setStatusMsg(`Stop failed: ${detailOf(e, "cancel endpoint unreachable")}`);
    }
  }

  function handleResetRun() {
    setShowResetModal(true);
  }

  async function confirmResetRun() {
    setShowResetModal(false);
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
  const assets = bible?.assets || [];
  const mastersCount = assets.length;
  const approvedCount = assets.filter(
    (a) => (a.status || "").toLowerCase() === "approved",
  ).length;
  const hasMasters = mastersCount > 0;
  const framesCount = useMemo(() => {
    const ids = new Set<string>();
    history.forEach((rec) => {
      const out = rec?.tool_output;
      if (out && out.frame_id && out.image_url) ids.add(out.frame_id);
    });
    return ids.size;
  }, [history]);

  const statusStrip = statusMsg ? (
    <div className="status-strip" role="status">
      <span className="status-dot" aria-hidden="true" />
      <span>{statusMsg}</span>
    </div>
  ) : null;

  const mastersNavItems: SectionNavItem[] = [
    {
      id: "inputs",
      label: "Inputs",
      icon: "⌨️",
      hint: "Run settings, screenplay and adapter status",
    },
    {
      id: "masters",
      label: "Master sheets",
      icon: "🖼️",
      badge: hasMasters ? `${approvedCount}/${mastersCount}` : undefined,
      hint:
        "Generated master reference sheets with HITL approval gates" +
        (hasMasters ? ` — ${approvedCount} of ${mastersCount} approved` : ""),
    },
  ];

  const storyboardNavItems: SectionNavItem[] = [
    {
      id: "inputs",
      label: "Inputs",
      icon: "⌨️",
      hint: "Run settings, screenplay and adapter status",
    },
    {
      id: "images",
      label: "Images",
      icon: "🎞️",
      badge: framesCount || undefined,
      hint: "Generated storyboard frames (created images)",
    },
    {
      id: "logs",
      label: "Agent logs",
      icon: "📋",
      badge: history.length || undefined,
      hint: "Per-agent execution log for the Phase 2 run",
    },
    {
      id: "metrics",
      label: "Metrics",
      icon: "📊",
      hint: "Run progress, budget and animatic readiness",
    },
    {
      id: "inspector",
      label: "Inspector",
      icon: "🔍",
      hint: "Per-stage outputs and evidence for the current run",
    },
  ];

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
      <ImageHoverPreview />
      <div className="top-stack">
        <header className="topbar">
          <span className="brand">
            <button
              type="button"
              className="genie-mini brand-lamp"
              onClick={() => setView("home")}
              title="Previs Genie — back to the start page"
              aria-label="Back to genie home"
            >
              <GenieLamp />
            </button>
            <span className="brand-text">
              <span className="brand-name">Previs Studio</span>
              <span className="brand-sub">Director AI · HITL Pipeline</span>
            </span>
          </span>
          <span className="header-right">
            <SysHud />
            <span className={badgeClass}>{badgeText}</span>
          </span>
        </header>
        {view === "masters" && (
          <SectionNav
            accent="masters"
            ariaLabel="Masters destinations"
            items={mastersNavItems}
            value={mastersTab}
            onChange={(id) => setMastersTab(id as MastersTab)}
          />
        )}
        {view === "storyboard" && (
          <SectionNav
            accent="storyboard"
            ariaLabel="Storyboard destinations"
            items={storyboardNavItems}
            value={storyboardTab}
            onChange={(id) => setStoryboardTab(id as StoryboardTab)}
          />
        )}
      </div>

      <div className="container">
        {view === "home" && <GenieHome onSelect={setView} />}

        {view === "masters" && (
          <section className="genie-section">
            <div className="page-head reveal-in">
              <div>
                <div className="page-eyebrow">Previs Studio · Masters</div>
                <h2 className="page-title">🖼️ Master Sheet Generation</h2>
                <p className="page-sub">
                  Extract assets from your screenplay, generate reference master sheets and
                  approve them through the HITL gate — then continue to Storyboard.
                </p>
              </div>
              <button type="button" className="btn-secondary" onClick={() => setView("home")}>
                ← Genie home
              </button>
            </div>

            {statusStrip}

            {mastersTab === "inputs" && (
              <div className="tab-body" role="tabpanel" id="spanel-inputs" aria-labelledby="stab-inputs">
                <PanelCard
                  icon="⌨️"
                  title="Run inputs"
                  description="Run & project IDs, image settings and the screenplay this generation will use."
                >
                  {scriptDock}
                  <div className="panel-actions">
                    {phase1Busy ? (
                      <button type="button" className="btn-phase1 btn-stop" onClick={stopPhase1}>
                        ■ Stop Phase 1
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn-phase1"
                        disabled={phase2Busy}
                        title={phase2Busy ? "Phase 2 is running — stop it first" : undefined}
                        onClick={() => void handleRunPhase1()}
                      >
                        Phase 1: Extract &amp; Generate Master Sheets
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn-approve"
                      disabled={phase1Busy || phase2Busy}
                      onClick={() => void handleApproveAll()}
                    >
                      Approve All Master Sheets
                    </button>
                    <span className="spacer" />
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => setMastersTab("masters")}
                    >
                      Review master sheets →
                    </button>
                  </div>
                </PanelCard>
                <PanelCard
                  icon="🔌"
                  title="Adapter status"
                  description="Live reachability of generation backends and tools (GET /health)."
                >
                  <AdapterChips health={health} error={healthError} />
                </PanelCard>
              </div>
            )}

            {mastersTab === "masters" && (
              <div className="tab-body" role="tabpanel" id="spanel-masters" aria-labelledby="stab-masters">
                {hasMasters ? (
                  <>
                    <AssetBiblePanel
                      bible={bible}
                      onApprove={(id) => void handleApproveAsset(id)}
                      onRegen={(id, note) => void handleRegenAsset(id, note)}
                    />
                    {bibleApproved && (
                      <div className="ready-strip card-enter">
                        <span>✓ All master sheets approved — ready for Phase 2!</span>
                        <button
                          type="button"
                          className="btn-primary"
                          onClick={() => setView("storyboard")}
                        >
                          🎞️ Storyboard →
                        </button>
                      </div>
                    )}
                  </>
                ) : (
                  <EmptyState
                    icon="🖼️"
                    title="No master sheets yet"
                    message="Nothing has been generated for this run. Go to Inputs, check the screenplay and image settings, then run Phase 1 — the generated master sheets will appear here for review and HITL approval."
                    actionLabel="⌨️ Go to inputs"
                    onAction={() => setMastersTab("inputs")}
                  />
                )}
              </div>
            )}
          </section>
        )}

        {view === "storyboard" && (
          <section className="genie-section">
            <div className="page-head reveal-in">
              <div>
                <div className="page-eyebrow">Previs Studio · Storyboard</div>
                <h2 className="page-title">🎞️ Storyboard Generation</h2>
                <p className="page-sub">
                  Run the continuity agent, then navigate between the created images, agent
                  logs, run metrics and per-stage inspector — one clean panel at a time.
                </p>
              </div>
              <button type="button" className="btn-secondary" onClick={() => setView("home")}>
                ← Genie home
              </button>
            </div>

            {statusStrip}

            {storyboardTab === "inputs" && (
              <div className="tab-body" role="tabpanel" id="spanel-inputs" aria-labelledby="stab-inputs">
                <PanelCard
                  icon="⌨️"
                  title="Run inputs"
                  description="Run & project IDs, step/budget limits, image settings and the screenplay."
                >
                  {scriptDock}
                  <div className="panel-actions">
                    {phase2Busy ? (
                      <button type="button" className="btn-primary btn-stop" onClick={() => void handleStopRun()}>
                        ■ Stop Phase 2
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn-primary"
                        disabled={phase1Busy}
                        title={phase1Busy ? "Phase 1 is running — stop it first" : undefined}
                        onClick={() => void handleStartRun()}
                      >
                        Phase 2: Run Continuity Storyboard
                      </button>
                    )}
                    <button className="btn-secondary" onClick={() => void refreshAll()}>
                      Refresh All
                    </button>
                    <button
                      type="button"
                      className="btn-danger"
                      disabled={phase1Busy || phase2Busy}
                      title={
                        phase1Busy || phase2Busy
                          ? "Stop the running phase first"
                          : "Deletes the whole run (Phase 1 + Phase 2)"
                      }
                      onClick={handleResetRun}
                    >
                      Reset Phase 2 Run
                    </button>
                    <span className="spacer" />
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => setStoryboardTab("logs")}
                    >
                      View live logs →
                    </button>
                  </div>
                </PanelCard>
                <PanelCard
                  icon="🔌"
                  title="Adapter status"
                  description="Live reachability of generation backends and tools (GET /health)."
                >
                  <AdapterChips health={health} error={healthError} />
                </PanelCard>
              </div>
            )}

            {storyboardTab === "images" && (
              <div className="tab-body" role="tabpanel" id="spanel-images" aria-labelledby="stab-images">
                <div className="tab-panel">
                  {framesCount ? (
                    <FramesGrid
                      history={history}
                      onRegenShot={(shotId, note) => void handleRegenShot(shotId, note)}
                      onApproveShot={(shotId) => void handleApproveShot(shotId)}
                    />
                  ) : (
                    <EmptyState
                      icon="🎞️"
                      title="No storyboard images yet"
                      message="The created images will appear here once a Phase 2 run finishes rendering frames. Start the continuity agent from Inputs — live progress is shown under Agent logs."
                      actionLabel="⌨️ Go to inputs"
                      onAction={() => setStoryboardTab("inputs")}
                    />
                  )}
                </div>
              </div>
            )}

            {storyboardTab === "logs" && (
              <div className="tab-body" role="tabpanel" id="spanel-logs" aria-labelledby="stab-logs">
                <div className="tab-panel">
                  {history.length ? (
                    <AgentLogsPanel history={history} />
                  ) : (
                    <EmptyState
                      icon="📋"
                      title="No agent logs yet"
                      message="Step-by-step agent activity will stream here while a Phase 2 run is executing. Start the run from Inputs and watch the continuity loop work."
                      actionLabel="⌨️ Go to inputs"
                      onAction={() => setStoryboardTab("inputs")}
                    />
                  )}
                </div>
              </div>
            )}

            {storyboardTab === "metrics" && (
              <div className="tab-body" role="tabpanel" id="spanel-metrics" aria-labelledby="stab-metrics">
                <PanelCard
                  icon="📊"
                  title="Run metrics"
                  description="Continuity agent status, progress, budget spend and animatic readiness."
                  actions={
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => setStoryboardTab("inspector")}
                    >
                      🔍 Stage inspector →
                    </button>
                  }
                >
                  <MetricsBar state={agentState} />
                </PanelCard>
              </div>
            )}

            {storyboardTab === "inspector" && (
              <div className="tab-body" role="tabpanel" id="spanel-inspector" aria-labelledby="stab-inspector">
                <div className="tab-panel">
                  <StagesInspector mainRunId={controls.runId} />
                </div>
              </div>
            )}
          </section>
        )}
      </div>
      <ConfirmModal
        open={showResetModal}
        title={`Reset run ${runId()}?`}
        message={
          <>
            This deletes the <b>WHOLE run</b> — Phase 1 assets, storyboard frames and agent logs —
            not just Phase 2. This cannot be undone.
          </>
        }
        confirmLabel="Reset everything"
        danger
        onConfirm={() => void confirmResetRun()}
        onCancel={() => setShowResetModal(false)}
      />
    </>
  );
}
