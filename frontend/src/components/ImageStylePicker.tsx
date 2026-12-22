import {
  STYLE_AXES,
  axesForStyleKey,
  resolveStyleKey,
  styleKeyForAxes,
  type StyleColor,
  type StyleFinish,
  type StyleMedium,
} from "../constants";

interface Props {
  value: string;
  onChange: (styleKey: string) => void;
}

const FINISH_OPTIONS: { id: StyleFinish; label: string; icon: string }[] = [
  { id: "sketch", label: "Sketch", icon: "✏️" },
  { id: "photo", label: "Photorealistic", icon: "📷" },
  { id: "arcane", label: "Arcane", icon: "🎨" },
];

const MEDIUM_OPTIONS: { id: StyleMedium; label: string }[] = [
  { id: "2d", label: "2D" },
  { id: "3d", label: "3D" },
];

const COLOR_OPTIONS: { id: StyleColor; label: string; icon: string }[] = [
  { id: "bw", label: "B&W", icon: "◐" },
  { id: "mono", label: "Monochrome", icon: "◑" },
  { id: "color", label: "Color", icon: "🌈" },
];

/**
 * Three-axis image-type picker: Finish (Sketch / Photorealistic / Arcane)
 * × Medium (2D / 3D) × Color (B&W / Monochrome / Color), resolved to the
 * canonical backend preset. Arcane is a painted 2D-over-3D blend, so the
 * medium axis locks to "blend" while it is selected. The resolved preset
 * label + description is shown so the choice is always explicit.
 */
export function ImageStylePicker({ value, onChange }: Props) {
  const canonical = resolveStyleKey(value);
  const axes = axesForStyleKey(canonical);
  const meta = STYLE_AXES[canonical];

  function pick(patch: Partial<{ color: StyleColor; medium: StyleMedium; finish: StyleFinish }>) {
    const next = { ...axes, ...patch };
    onChange(styleKeyForAxes(next.color, next.medium, next.finish));
  }

  const arcane = axes.finish === "arcane";

  return (
    <div className="style-picker" role="group" aria-label="Image type">
      <div className="style-picker-row">
        <span className="style-axis-label">Finish</span>
        <span className="style-pills">
          {FINISH_OPTIONS.map((o) => (
            <button
              key={o.id}
              type="button"
              className={`style-pill${axes.finish === o.id ? " active" : ""}`}
              aria-pressed={axes.finish === o.id}
              title={
                o.id === "arcane"
                  ? "Arcane: stylized 3D models finished with hand-painted 2D brushstrokes — moving concept art"
                  : o.id === "photo"
                    ? "Photorealistic rendering"
                    : "Hand-drawn sketch"
              }
              onClick={() => pick({ finish: o.id })}
            >
              <span aria-hidden="true">{o.icon}</span> {o.label}
            </button>
          ))}
        </span>
      </div>
      <div className="style-picker-row">
        <span className="style-axis-label">Medium</span>
        <span className="style-pills">
          {MEDIUM_OPTIONS.map((o) => (
            <button
              key={o.id}
              type="button"
              className={`style-pill${axes.medium === o.id ? " active" : ""}`}
              aria-pressed={axes.medium === o.id}
              disabled={arcane}
              title={arcane ? "Arcane blends 2D painting over 3D models" : undefined}
              onClick={() => pick({ medium: o.id })}
            >
              {o.label}
            </button>
          ))}
          {arcane ? <span className="style-blend-note">2D + 3D blend</span> : null}
        </span>
      </div>
      <div className="style-picker-row">
        <span className="style-axis-label">Color</span>
        <span className="style-pills">
          {COLOR_OPTIONS.map((o) => (
            <button
              key={o.id}
              type="button"
              className={`style-pill${axes.color === o.id ? " active" : ""}`}
              aria-pressed={axes.color === o.id}
              onClick={() => pick({ color: o.id })}
            >
              <span aria-hidden="true">{o.icon}</span> {o.label}
            </button>
          ))}
        </span>
      </div>
      <div className="style-picker-summary" aria-live="polite">
        <b>{meta.label}</b>
        <span> — {meta.blurb}</span>
      </div>
    </div>
  );
}
