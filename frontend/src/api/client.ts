/**
 * Typed fetch layer for the Previs Director API.
 *
 * Every helper resolves with the parsed JSON body on success and rejects
 * with an ApiError (carrying HTTP status + parsed body) otherwise, so
 * callers can surface backend `detail` messages exactly like the legacy
 * page did. All paths are same-origin relative URLs; in Vite dev mode the
 * proxy forwards them to the backend.
 */

import type {
  AgentState,
  AssetBible,
  HealthResponse,
  RunResult,
  SysMetrics,
} from "../types";

export class ApiError extends Error {
  readonly status: number;
  readonly data: unknown;

  constructor(status: number, data: unknown, path: string) {
    const detail =
      data && typeof data === "object" && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : `HTTP ${status}`;
    super(`${detail} (${path})`);
    this.status = status;
    this.data = data;
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  const data: unknown = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, data, path);
  return data as T;
}

function jsonPost(body: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

const runBase = (runId: string) => `/runs/${encodeURIComponent(runId)}`;

// ---- health / system -------------------------------------------------------

export const getHealth = () => apiFetch<HealthResponse>("/health");

export const getSysMetrics = (signal?: AbortSignal) =>
  apiFetch<SysMetrics>(`/studio/sys-metrics?t=${Date.now()}`, {
    signal,
    cache: "no-store",
  });

// ---- Phase 1: Asset Bible --------------------------------------------------

export interface ExtractRequest {
  project_id: string;
  screenplay_text: string;
  image_style: string;
  model_name: string;
  image_backend: string;
  generate_sheets: boolean;
}

export const getAssets = (runId: string) =>
  apiFetch<AssetBible>(`${runBase(runId)}/assets`);

export const extractAndGenerate = (runId: string, body: ExtractRequest, signal?: AbortSignal) =>
  apiFetch<AssetBible>(`${runBase(runId)}/assets/extract-and-generate`, {
    ...jsonPost(body),
    signal,
  });

export const approveAsset = (runId: string, assetId: string) =>
  apiFetch<unknown>(`${runBase(runId)}/assets/${encodeURIComponent(assetId)}/approve`, {
    method: "POST",
  });

export const approveAllAssets = (runId: string) =>
  apiFetch<unknown>(`${runBase(runId)}/assets/approve-all`, { method: "POST" });

export interface RegenAssetBody {
  reviewer_note: string;
  image_style: string;
  model_name: string;
  image_backend: string;
}

export const regenerateAsset = (runId: string, assetId: string, body: RegenAssetBody) =>
  apiFetch<unknown>(
    `${runBase(runId)}/assets/${encodeURIComponent(assetId)}/regenerate`,
    jsonPost(body),
  );

// ---- Phase 2: agent --------------------------------------------------------

export const getAgentState = (runId: string) =>
  apiFetch<AgentState>(`${runBase(runId)}/agent/state`);

export interface RunAgentBody {
  project_id: string;
  screenplay_text: string;
  max_steps: number;
  max_budget_usd: number;
  image_style: string;
  model_name: string;
  image_backend: string;
}

export const runAgent = (runId: string, body: RunAgentBody) =>
  apiFetch<RunResult>(`${runBase(runId)}/agent/run`, jsonPost(body));

/** Cooperative stop: asks the controller loop to finish as "cancelled"
 *  after its current step. */
export const cancelAgent = (runId: string) =>
  apiFetch<unknown>(`${runBase(runId)}/agent/cancel`, { method: "POST" });

export const resetAgent = (runId: string) =>
  apiFetch<unknown>(`${runBase(runId)}/agent/reset`, { method: "DELETE" });

export interface RegenShotBody {
  reviewer_note: string;
  image_style: string;
  model_name: string;
  image_backend: string;
}

export const regenerateShot = (runId: string, shotId: string, body: RegenShotBody) =>
  apiFetch<unknown>(
    `${runBase(runId)}/agent/shots/${encodeURIComponent(shotId)}/regenerate`,
    jsonPost(body),
  );

export const approveShot = (runId: string, shotId: string) =>
  apiFetch<unknown>(`${runBase(runId)}/agent/shots/${encodeURIComponent(shotId)}/approve`, {
    method: "POST",
  });
