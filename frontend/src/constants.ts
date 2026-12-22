/** Static option sets + tab/stage definitions ported from the legacy Studio page. */

/**
 * Image type is selected on three axes — color (bw/mono/color), medium
 * (2d/3d) and finish (sketch/photo/arcane) — then resolved to one
 * canonical preset key understood by the backend. Mirrors
 * `STYLE_AXES`/`style_key_for_axes` in src/previs/agents/image_styles.py.
 */
export type StyleColor = "bw" | "mono" | "color";
export type StyleMedium = "2d" | "3d" | "blend";
export type StyleFinish = "sketch" | "photo" | "arcane";

export interface StyleAxes {
  color: StyleColor;
  medium: StyleMedium;
  finish: StyleFinish;
}

export const STYLE_AXES: Record<string, StyleAxes & { label: string; blurb: string }> = {
  sketch_line_drawing: {
    color: "bw",
    medium: "2d",
    finish: "sketch",
    label: "2D Sketch · B&W Line",
    blurb: "black-and-white pencil & ink technical line drawing, zero color",
  },
  pencil_monochrome: {
    color: "mono",
    medium: "2d",
    finish: "sketch",
    label: "2D Sketch · Monochrome",
    blurb: "graphite pencil drawing with soft grayscale tonal shading",
  },
  sketch_color: {
    color: "color",
    medium: "2d",
    finish: "sketch",
    label: "2D Sketch · Color",
    blurb: "colored-pencil washes over visible pencil linework",
  },
  photoreal_grayscale: {
    color: "bw",
    medium: "2d",
    finish: "photo",
    label: "2D Photo · B&W",
    blurb: "photorealistic grayscale rendering, studio tonal clarity",
  },
  photoreal_monochrome: {
    color: "mono",
    medium: "2d",
    finish: "photo",
    label: "2D Photo · Monochrome",
    blurb: "black-and-white photograph with film grain and dramatic contrast",
  },
  photoreal_color: {
    color: "color",
    medium: "2d",
    finish: "photo",
    label: "2D Photo · Color",
    blurb: "photorealistic color cinematography, natural vivid color",
  },
  wireframe_3d: {
    color: "bw",
    medium: "3d",
    finish: "sketch",
    label: "3D Technical · B&W",
    blurb: "CAD-style 3D wireframe on dark background, engineering drawing",
  },
  clay_3d: {
    color: "mono",
    medium: "3d",
    finish: "photo",
    label: "3D Clay · Monochrome",
    blurb: "matte grey clay render emphasizing pure form and surface",
  },
  recon_3d_photoreal: {
    color: "color",
    medium: "3d",
    finish: "photo",
    label: "3D Photo · Color",
    blurb: "photorealistic 3D reconstruction with PBR materials and GI lighting",
  },
  arcane_painted: {
    color: "color",
    medium: "blend",
    finish: "arcane",
    label: "Arcane Painted · Color",
    blurb:
      "stylized 3D models finished with hand-painted 2D brushstrokes — every frame like moving concept art",
  },
  arcane_painted_mono: {
    color: "mono",
    medium: "blend",
    finish: "arcane",
    label: "Arcane Painted · Monochrome",
    blurb: "the same painterly 2D-over-3D concept-art treatment, fully desaturated",
  },
};

const STYLE_ALIASES: Record<string, string> = {
  storyboard: "sketch_line_drawing",
  lineart: "sketch_line_drawing",
  sketch_2d_bw: "sketch_line_drawing",
  sketch_3d_bw: "wireframe_3d",
  arcane: "arcane_painted",
  painterly: "arcane_painted",
  pencil_mono: "pencil_monochrome",
  color_sketch: "sketch_color",
  wireframe: "wireframe_3d",
  color_photo: "photoreal_color",
  photo_color: "photoreal_color",
};

export function resolveStyleKey(key: string | null | undefined): string {
  const k = (key || "").trim().toLowerCase();
  const resolved = STYLE_ALIASES[k] ?? k;
  return resolved in STYLE_AXES ? resolved : "sketch_line_drawing";
}

export function axesForStyleKey(key: string | null | undefined): StyleAxes {
  const meta = STYLE_AXES[resolveStyleKey(key)];
  return { color: meta.color, medium: meta.medium, finish: meta.finish };
}

const AXIS_STYLE_TABLE: Record<string, string> = {
  "arcane|blend|color": "arcane_painted",
  "arcane|blend|mono": "arcane_painted_mono",
  "arcane|blend|bw": "arcane_painted_mono",
  "sketch|2d|bw": "sketch_line_drawing",
  "sketch|2d|mono": "pencil_monochrome",
  "sketch|2d|color": "sketch_color",
  "sketch|3d|bw": "wireframe_3d",
  "sketch|3d|mono": "clay_3d",
  "sketch|3d|color": "sketch_color",
  "photo|2d|bw": "photoreal_grayscale",
  "photo|2d|mono": "photoreal_monochrome",
  "photo|2d|color": "photoreal_color",
  "photo|3d|bw": "clay_3d",
  "photo|3d|mono": "clay_3d",
  "photo|3d|color": "recon_3d_photoreal",
};

export function styleKeyForAxes(color: StyleColor, medium: StyleMedium, finish: StyleFinish): string {
  const m = finish === "arcane" ? "blend" : medium === "blend" ? (finish === "photo" ? "3d" : "2d") : medium;
  return AXIS_STYLE_TABLE[`${finish}|${m}|${color}`] ?? "sketch_line_drawing";
}

/** Flat preset list (kept for compatibility; the picker uses the axes). */
export const IMAGE_STYLES = Object.entries(STYLE_AXES).map(([value, meta]) => ({
  value,
  label: meta.label,
}));

export const MODELS = [
  { value: "flux-1-schnell", label: "Model: FLUX.1 schnell (Fast 4-step)" },
  { value: "z-image-turbo", label: "Model: Z-Image Turbo (BF16)" },
] as const;

export const IMAGE_BACKENDS = [
  {
    value: "comfyui",
    label: "Backend: ComfyUI (live AI generation)",
    title:
      "Which image generator Phase 1/2 actually call. ComfyUI requires a reachable ComfyUI server (COMFYUI_URL, default http://host.docker.internal:8188); if it is unreachable the run fails loudly instead of drawing placeholder cards.",
  },
  {
    value: "placeholder",
    label: "Backend: Placeholder cards (offline demo, no AI)",
    title: "Offline demo cards; no AI generation.",
  },
] as const;

export const AGENT_TABS = [
  { id: "all", label: "All Agents" },
  { id: "planner", label: "Planner / Controller" },
  { id: "parser", label: "ScreenplayParser" },
  { id: "renderer", label: "RenderRouter (ComfyUI)" },
  { id: "critic", label: "VisualCritic" },
  { id: "continuity", label: "ContinuityAuditor" },
  { id: "manifest", label: "AnimaticManifest" },
] as const;

export interface StageDef {
  id: string;
  label: string;
  subs: { id: string; label: string }[];
}

export const STAGE_DEFS: StageDef[] = [
  {
    id: "orchestrator",
    label: "1. Orchestrator",
    subs: [
      { id: "summary", label: "Run Summary" },
      { id: "governance", label: "Budget & Kill-Switches" },
      { id: "raw", label: "Raw State JSON" },
    ],
  },
  {
    id: "planner",
    label: "2. Planner / Router",
    subs: [
      { id: "decisions", label: "Decisions Timeline" },
      { id: "tools", label: "Tool Calls" },
    ],
  },
  {
    id: "parser",
    label: "3. Parser & Prompts",
    subs: [
      { id: "scenes", label: "Scenes (SC_001..SC_N)" },
      { id: "prompts", label: "Compiled Prompts" },
    ],
  },
  {
    id: "render",
    label: "4. Render & Critic",
    subs: [
      { id: "gallery", label: "Rendered Frames" },
      { id: "critic", label: "Critic Scores" },
      { id: "meta", label: "Render Meta" },
    ],
  },
  {
    id: "continuity",
    label: "5. Continuity Auditor",
    subs: [
      { id: "locks", label: "Scene Lock Status" },
      { id: "audit", label: "Audit Report" },
    ],
  },
  {
    id: "animatic",
    label: "6. Animatic & Traces",
    subs: [
      { id: "manifest", label: "Manifest Summary" },
      { id: "traces", label: "Step Latency & Cost" },
    ],
  },
];

export const SAMPLE_SCRIPT = `EXT. NEON ELEVATED STATION - NIGHT
Lone courier Mara adjusts her black leather satchel beside her cracked smartwatch.
INT. ABANDONED SERVER VAULT - NIGHT
Mara grabs the gold neural drive as a security drone descends.`;
