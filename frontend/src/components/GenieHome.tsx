import { useState } from "react";

import { GenieLamp } from "./GenieLamp";

export type StudioView = "home" | "masters" | "storyboard";

interface OptionDef {
  id: Exclude<StudioView, "home">;
  icon: string;
  label: string; // one word, per spec
  title: string;
  description: string;
  orbClass: string;
}

const OPTIONS: OptionDef[] = [
  {
    id: "masters",
    icon: "🖼️",
    label: "Masters",
    title: "Master Sheet Generation",
    description:
      "Phase 1 extracts characters, locations and props from your screenplay and renders approved master reference sheets — the Asset Bible that anchors every later frame.",
    orbClass: "orb-masters",
  },
  {
    id: "storyboard",
    icon: "🎞️",
    label: "Storyboard",
    title: "Storyboard Generation",
    description:
      "Phase 2 runs the autonomous continuity agent: it plans shots, renders each frame, critiques it, locks continuity, and builds your animatic.",
    orbClass: "orb-storyboard",
  },
];

/**
 * One-page_dynamic entry: the animated genie lamp appears center-stage on
 * page open, then offers two one-word options (Masters / Storyboard).
 * Hovering (or, on touch devices, first tap) shows the description popup
 * at the bottom of the icon; clicking (or tapping again / "Open") reveals
 * that generation block on the same page.
 */
export function GenieHome({ onSelect }: { onSelect: (view: StudioView) => void }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const [coarse] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(pointer: coarse)").matches,
  );

  function handleOrbClick(opt: OptionDef) {
    if (coarse && openId !== opt.id) {
      setOpenId(opt.id); // first tap on touch: show description popup
      return;
    }
    onSelect(opt.id);
  }

  return (
    <div className="genie-home">
      <div className="genie-stage" aria-hidden="true">
        <span className="smoke puff-1" />
        <span className="smoke puff-2" />
        <span className="smoke puff-3" />
        <span className="smoke puff-4" />
        <span className="smoke puff-5" />
        <div className="genie-glowpool" />
        <div className="genie-lamp-float">
          <GenieLamp className="genie-lamp-hero" />
        </div>
      </div>

      <h2 className="genie-title">Rub the lamp, director.</h2>
      <p className="genie-sub">What shall the genie conjure first?</p>

      <div className="genie-options">
        {OPTIONS.map((opt, i) => (
          <div
            key={opt.id}
            className="orb-wrap"
            style={{ animationDelay: `${150 + i * 160}ms` }}
            onMouseEnter={() => {
              if (!coarse) setOpenId(opt.id);
            }}
            onMouseLeave={() => {
              if (!coarse) setOpenId((cur) => (cur === opt.id ? null : cur));
            }}
          >
            <button
              type="button"
              className={`genie-orb ${opt.orbClass}`}
              aria-haspopup="true"
              aria-expanded={openId === opt.id}
              aria-label={`${opt.title} — open the ${opt.label} block`}
              onClick={() => handleOrbClick(opt)}
              onFocus={() => setOpenId(opt.id)}
              onBlur={() => {
                if (!coarse) setOpenId((cur) => (cur === opt.id ? null : cur));
              }}
            >
              <span className="orb-icon" aria-hidden="true">
                {opt.icon}
              </span>
              <span className="orb-label">{opt.label}</span>
            </button>
            {openId === opt.id && (
              <div className="orb-popup" role="tooltip">
                <b>{opt.title}</b>
                <p>{opt.description}</p>
                <button
                  type="button"
                  className="orb-open"
                  onClick={() => onSelect(opt.id)}
                >
                  Open {opt.label} →
                </button>
              </div>
            )}
          </div>
        ))}
      </div>

      <p className="genie-hint">
        Tip: Phase 1 is optional — Storyboard can run directly from the screenplay.
      </p>
    </div>
  );
}
