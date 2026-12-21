import type { HealthResponse } from "../types";

function Chip({ label, ok, detail }: { label: string; ok: boolean | null | undefined; detail?: string }) {
  const cls = ok === true ? "chip chip-ok" : ok === false ? "chip chip-err" : "chip chip-unknown";
  const txt = ok === true ? "✓" : ok === false ? "✗" : "–";
  return (
    <span className={cls}>
      {txt} {label}
      {detail ? ` (${detail})` : ""}
    </span>
  );
}

/**
 * Live adapter reachability chips, fed by GET /health (10s server cache).
 * Mirrors the legacy panel: green reachable, red unreachable, grey unknown.
 */
export function AdapterChips({ health, error }: { health: HealthResponse | null; error: string | null }) {
  if (error) {
    return (
      <div className="adapter-status" title="Live reachability of optional adapters, from GET /health">
        <span className="adapter-error">Adapters: health check failed ({error})</span>
      </div>
    );
  }
  const a = health?.adapters ?? {};
  const chips: React.ReactNode[] = [];
  if (a.comfyui) {
    chips.push(
      <Chip
        key="comfyui"
        label="ComfyUI"
        ok={a.comfyui.reachable}
        detail={
          a.comfyui.reachable
            ? (a.comfyui.reachable_url ?? undefined)
            : `tried ${(a.comfyui.candidates ?? []).join(", ")}`
        }
      />,
    );
  }
  if (a.llm) {
    chips.push(
      <Chip
        key="llm"
        label="LLM planner"
        ok={a.llm.enabled ? a.llm.reachable : null}
        detail={a.llm.enabled ? a.llm.base_url : "deterministic profile"}
      />,
    );
  }
  if (a.vlm) {
    chips.push(
      <Chip key="vlm" label="VLM critic" ok={a.vlm.enabled ? a.vlm.reachable : null} detail={a.vlm.enabled ? "enabled" : "off"} />,
    );
  }
  if (a.image_to_3d) {
    chips.push(
      <Chip
        key="image3d"
        label="Image-to-3D"
        ok={a.image_to_3d.enabled ? a.image_to_3d.reachable : null}
        detail={a.image_to_3d.enabled ? a.image_to_3d.configured_url : "not configured"}
      />,
    );
  }
  if (a.trimesh) chips.push(<Chip key="trimesh" label="Trimesh" ok={a.trimesh.installed} />);
  if (a.cadquery) chips.push(<Chip key="cadquery" label="CadQuery" ok={a.cadquery.installed} />);
  if (a.ffmpeg) chips.push(<Chip key="ffmpeg" label="FFmpeg" ok={a.ffmpeg.available} />);
  if (a.kafka) {
    chips.push(
      <Chip key="kafka" label="Kafka" ok={null} detail={a.kafka.enabled ? a.kafka.bootstrap_servers : "outbox only"} />,
    );
  }

  return (
    <div className="adapter-status" title="Live reachability of optional adapters, from GET /health">
      <span className="adapter-label">Adapters:</span>
      {chips.length ? (
        chips
      ) : (
        <span className="adapter-label">checking…</span>
      )}
    </div>
  );
}
