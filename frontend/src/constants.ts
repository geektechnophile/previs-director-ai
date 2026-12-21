/** Static option sets + tab/stage definitions ported from the legacy Studio page. */

export const IMAGE_STYLES = [
  { value: "sketch_line_drawing", label: "1. Sketch / Line Drawing" },
  { value: "photoreal_grayscale", label: "2. Photorealistic Grayscale Rendering" },
  { value: "photoreal_monochrome", label: "3. Photorealistic Monochrome Rendering" },
  { value: "recon_3d_photoreal", label: "4. 3D Photorealistic Reconstruction" },
  { value: "clay_3d", label: "5. 3D Clay Rendering" },
] as const;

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
