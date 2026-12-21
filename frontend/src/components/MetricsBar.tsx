import type { AgentState } from "../types";

function MetricCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="card">
      <div className="label">{label}</div>
      <div className="val">{value}</div>
    </div>
  );
}

/** Phase 2 metric cards + progress bar (legacy parity). */
export function MetricsBar({ state }: { state: AgentState | null }) {
  const status = state?.status || "—";
  const stepCount = state?.step_count || 0;
  const maxSteps = state?.max_steps || 0;
  const pct = maxSteps ? Math.min(100, Math.round((stepCount / maxSteps) * 100)) : 0;
  const barPct = state?.status === "completed" ? 100 : pct;

  return (
    <>
      <div className="metrics">
        <MetricCard label="Phase 2 Status" value={status} />
        <MetricCard label="Progress" value={`${stepCount} / ${maxSteps}`} />
        <MetricCard label="Scenes" value={String(state?.scenes_count || 0)} />
        <MetricCard label="Frames" value={String(state?.frames_count || 0)} />
        <MetricCard label="Budget Spent" value={`$${Number(state?.spent_budget_usd || 0).toFixed(3)}`} />
        <MetricCard label="Animatic Ready" value={state?.animatic_ready ? "Yes" : "No"} />
      </div>
      <div className="progress-wrap">
        <div id="progressBar" className="progress-bar" style={{ width: `${barPct}%` }} />
      </div>
    </>
  );
}
