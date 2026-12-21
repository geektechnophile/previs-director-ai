import { useId } from "react";

/**
 * Animated genie lamp (inline SVG, gold gradient). Sparkles above the
 * spout twinkle via CSS (`.lamp-spark`). Used large on the home stage and
 * small as the header dock button that returns to the genie home.
 */
export function GenieLamp({ className = "" }: { className?: string }) {
  const uid = useId().replace(/[^a-zA-Z0-9]/g, "");
  const gradId = `lamp-gold-${uid}`;
  return (
    <svg className={`genie-lamp ${className}`} viewBox="0 0 240 150" role="img" aria-label="Genie lamp">
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#fde68a" />
          <stop offset="45%" stopColor="#f59e0b" />
          <stop offset="100%" stopColor="#b45309" />
        </linearGradient>
      </defs>

      {/* sparkles drifting from the spout */}
      <g fill="#fde68a">
        <g transform="translate(214 40) scale(0.9)">
          <path className="lamp-spark spark-1" d="M0 -11 L2.8 -2.8 L11 0 L2.8 2.8 L0 11 L-2.8 2.8 L-11 0 L-2.8 -2.8Z" />
        </g>
        <g transform="translate(196 24) scale(0.7)">
          <path className="lamp-spark spark-2" d="M0 -8 L2 -2 L8 0 L2 2 L0 8 L-2 2 L-8 0 L-2 -2Z" />
        </g>
        <g transform="translate(226 26) scale(0.55)">
          <path className="lamp-spark spark-3" d="M0 -7 L1.8 -1.8 L7 0 L1.8 1.8 L0 7 L-1.8 1.8 L-7 0 L-1.8 -1.8Z" />
        </g>
      </g>

      {/* knob + lid */}
      <circle cx="88" cy="30" r="8" fill={`url(#${gradId})`} />
      <rect x="84" y="36" width="8" height="9" fill={`url(#${gradId})`} />
      <path d="M56 63 Q88 38 120 63 Z" fill={`url(#${gradId})`} />
      <rect x="52" y="61" width="72" height="7" rx="3.5" fill={`url(#${gradId})`} />

      {/* handle */}
      <path
        d="M36 84 Q6 80 11 58 Q14 43 30 46 Q43 49 40 62 Q38 71 30 68"
        fill="none"
        stroke={`url(#${gradId})`}
        strokeWidth="7"
        strokeLinecap="round"
      />

      {/* body */}
      <path
        d="M28 84 Q88 63 150 84 Q148 118 104 127 L72 127 Q30 118 28 84 Z"
        fill={`url(#${gradId})`}
      />
      {/* spout */}
      <path
        d="M144 88 Q180 82 211 56 Q216 50 209 47 Q176 60 142 70 Z"
        fill={`url(#${gradId})`}
      />
      {/* foot */}
      <path d="M66 127 h44 l9 12 h-62 Z" fill={`url(#${gradId})`} />

      {/* highlight */}
      <ellipse cx="82" cy="94" rx="24" ry="8" fill="#ffffff" opacity="0.18" transform="rotate(-8 82 94)" />
    </svg>
  );
}
