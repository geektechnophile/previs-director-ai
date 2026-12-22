import { IMAGE_BACKENDS, MODELS } from "../constants";
import type { Controls } from "../types";
import { ImageStylePicker } from "./ImageStylePicker";

interface Props {
  controls: Controls;
  onChange: (patch: Partial<Controls>) => void;
}

/**
 * Run/project/budget/model/backend controls grid, followed by the
 * three-axis image-type picker (Finish × Medium × Color) which resolves
 * to the canonical backend style key sent as `image_style`.
 */
export function ControlsBar({ controls, onChange }: Props) {
  return (
    <>
    <div className="controls">
      <input
        aria-label="Run ID"
        value={controls.runId}
        placeholder="Run ID"
        onChange={(e) => onChange({ runId: e.target.value })}
      />
      <input
        aria-label="Project ID"
        value={controls.projectId}
        placeholder="Project ID"
        onChange={(e) => onChange({ projectId: e.target.value })}
      />
      <input
        aria-label="Max Steps"
        type="number"
        value={controls.maxSteps}
        placeholder="Max Steps"
        onChange={(e) => onChange({ maxSteps: Number(e.target.value) })}
      />
      <input
        aria-label="Budget USD"
        type="number"
        step="0.1"
        value={controls.maxBudget}
        placeholder="Budget USD"
        onChange={(e) => onChange({ maxBudget: Number(e.target.value) })}
      />
      <select
        aria-label="Model"
        value={controls.modelName}
        onChange={(e) => onChange({ modelName: e.target.value })}
      >
        {MODELS.map((m) => (
          <option key={m.value} value={m.value}>
            {m.label}
          </option>
        ))}
      </select>
      <select
        aria-label="Image backend"
        value={controls.imageBackend}
        title={IMAGE_BACKENDS.find((b) => b.value === controls.imageBackend)?.title}
        onChange={(e) => onChange({ imageBackend: e.target.value })}
      >
        {IMAGE_BACKENDS.map((b) => (
          <option key={b.value} value={b.value} title={b.title}>
            {b.label}
          </option>
        ))}
      </select>
      <label className="autopoll-label">
        <input
          type="checkbox"
          checked={controls.autoPoll}
          onChange={(e) => onChange({ autoPoll: e.target.checked })}
        />{" "}
        Live Auto-Poll (1.5s)
      </label>
    </div>
    <ImageStylePicker
      value={controls.imageStyle}
      onChange={(imageStyle) => onChange({ imageStyle })}
    />
    </>
  );
}
