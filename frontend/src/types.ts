/** API payload types mirroring the FastAPI contracts (asset_routes / agent_routes). */

export interface Artefact {
  artefact_id?: string;
  kind?: string;
  format?: string;
  uri?: string;
  is_placeholder?: boolean;
  adapter_name?: string | null;
  model_id?: string | null;
  generation_metadata?: Record<string, unknown>;
}

export interface EvidenceSource {
  source_id: string;
  uri?: string | null;
  authority?: string | null;
  source_hash?: string | null;
  source_type?: string;
}

export interface TrackedProperty {
  property_id?: string;
  name: string;
  value?: number | string | null;
  unit?: string | null;
  provenance?: string;
  confidence?: number;
  evidence_refs?: string[];
  resolution_note?: string | null;
}

export interface ValidationReport {
  gate: string;
  passed: boolean;
  waived?: boolean;
}

export interface AssetIdentity {
  asset_id: string;
  canonical_name: string;
  domain?: string;
  category?: string;
  aliases?: string[];
}

export interface Asset {
  identity: AssetIdentity;
  status?: string;
  revision?: number;
  reviewer_note?: string;
  image_url?: string;
  artefacts?: Artefact[];
  validation_reports?: ValidationReport[];
  properties?: TrackedProperty[];
  evidence?: EvidenceSource[];
  [key: string]: unknown;
}

export interface AssetBible {
  run_id?: string;
  assets?: Asset[];
  phase_status?: string;
  waivers?: Record<string, unknown>[];
}

export interface CriticResult {
  passed?: boolean;
  score?: number;
  defect_reason?: string;
  method?: string;
  byte_size?: number;
  [key: string]: unknown;
}

export interface CameraPlan {
  lens_mm?: number | null;
  camera_height_m?: number | null;
  azimuth_deg?: number | null;
  elevation_deg?: number | null;
  framing?: string | null;
  movement?: string | null;
  [key: string]: unknown;
}

export interface CameraRoute {
  reference_source?: string;
  previous_frame_id?: string | null;
  denoise?: number;
  reference_image_path?: string | null;
  reconstruction_note?: string | null;
}

export interface ToolOutput {
  frame_id?: string;
  scene_id?: string;
  shot_id?: string;
  revision?: number;
  image_url?: string;
  prompt?: string;
  generated?: boolean;
  critic?: CriticResult;
  camera?: CameraPlan;
  camera_route?: CameraRoute;
  render_meta?: Record<string, unknown>;
  latency_ms?: number;
  [key: string]: unknown;
}

export interface AgentDecision {
  status?: string;
  reason?: string;
  confidence?: number;
  action?: {
    tool_name?: string;
    arguments?: Record<string, unknown>;
    rationale?: string;
  } | null;
  [key: string]: unknown;
}

export interface StepRecord {
  step_number: number;
  phase: string;
  decision?: AgentDecision;
  tool_output?: ToolOutput;
  cost_delta_usd?: number;
  observation_summary?: Record<string, unknown>;
  timestamp_utc?: string;
  error?: string | null;
  [key: string]: unknown;
}

export interface AgentState {
  status?: string;
  step_count?: number;
  max_steps?: number;
  max_budget_usd?: number;
  spent_budget_usd?: number;
  scenes_count?: number;
  frames_count?: number;
  animatic_ready?: boolean;
  goal?: string | null;
  no_progress_streak?: number;
  last_state_fingerprint?: string | null;
  last_error?: string | null;
  history?: StepRecord[];
  [key: string]: unknown;
}

export interface RunResult {
  final_status?: string;
  steps_executed?: number;
  spent_budget_usd?: number;
  last_error?: string | null;
  state?: AgentState;
  [key: string]: unknown;
}

export interface AdapterProbe {
  reachable?: boolean | null;
  enabled?: boolean;
  installed?: boolean;
  available?: boolean;
  base_url?: string;
  configured_url?: string;
  reachable_url?: string | null;
  candidates?: string[];
  bootstrap_servers?: string;
  [key: string]: unknown;
}

export interface HealthResponse {
  status?: string;
  adapters?: Record<string, AdapterProbe>;
  [key: string]: unknown;
}

export interface SysMetrics {
  cpu_pct?: number;
  ram_used_gb?: number;
  ram_total_gb?: number;
  gpu_pct?: number;
  vram_used_gb?: number;
  vram_total_gb?: number;
  [key: string]: unknown;
}

export interface Controls {
  runId: string;
  projectId: string;
  maxSteps: number;
  maxBudget: number;
  imageStyle: string;
  modelName: string;
  imageBackend: string;
  autoPoll: boolean;
}
