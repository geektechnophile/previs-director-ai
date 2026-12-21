import type { Controls } from "../types";
import { ControlsBar } from "./ControlsBar";

interface Props {
  controls: Controls;
  onChange: (patch: Partial<Controls>) => void;
  screenplay: string;
  onScreenplay: (text: string) => void;
  onLoadSample: () => void;
}

/**
 * Shared first block of both generation sections ("one by one" step 1):
 * run settings + screenplay editor. The same state backs both sections, so
 * switching between Masters and Storyboard never loses the script.
 */
export function ScriptDock({ controls, onChange, screenplay, onScreenplay, onLoadSample }: Props) {
  return (
    <div className="script-dock">
      <ControlsBar controls={controls} onChange={onChange} />
      <textarea
        aria-label="Screenplay"
        placeholder="Paste bounded multi-scene screenplay (INT./EXT. sluglines)..."
        value={screenplay}
        onChange={(e) => onScreenplay(e.target.value)}
      />
      <div className="script-dock-row">
        <button type="button" className="btn-secondary" onClick={onLoadSample}>
          Load sample screenplay
        </button>
      </div>
    </div>
  );
}
