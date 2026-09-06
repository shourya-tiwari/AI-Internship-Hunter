/** Client for the pipeline control API (see docs/API_SPEC.md 4.11). */

import { apiData, apiFetch } from "@/lib/api";

import type { Page } from "./types";

export interface StageRun {
  id: string;
  name: string;
  status: string;
  stats: Record<string, unknown>;
  error: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface PipelineRun {
  id: string;
  kind: string;
  trigger: string;
  correlation_id: string | null;
  status: string;
  stats: Record<string, unknown>;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  stage_runs: StageRun[];
}

export interface ProviderInfo {
  key: string;
  kind: string;
  enabled: boolean;
  requires_config: string[];
  configured: boolean;
  config: Record<string, unknown>;
  last_run: {
    status: string;
    stats: Record<string, unknown>;
    error: string | null;
    at: string;
  } | null;
}

export const pipelineApi = {
  listRuns: (token: string | null, params: Record<string, string | number> = {}) =>
    apiFetch<Page<PipelineRun>>(`/api/v1/pipeline/runs?${new URLSearchParams(params as never)}`, {
      token,
    }),
  getRun: (token: string | null, id: string) =>
    apiData<PipelineRun>(`/api/v1/pipeline/runs/${id}`, { token }),
  triggerDiscovery: (token: string | null, providers?: string[]) =>
    apiData<{ run_id: string; kind: string; status: string }>(
      "/api/v1/pipeline/stages/discovery:run",
      { token, method: "POST", body: { params: providers ? { providers } : {} } },
    ),
  cancelRun: (token: string | null, id: string) =>
    apiData<PipelineRun>(`/api/v1/pipeline/runs/${id}/cancel`, { token, method: "POST" }),
  listProviders: (token: string | null) =>
    apiData<ProviderInfo[]>("/api/v1/pipeline/providers", { token }),
  patchProvider: (
    token: string | null,
    key: string,
    patch: { enabled?: boolean; config?: Record<string, unknown> },
  ) =>
    apiData<ProviderInfo>(`/api/v1/pipeline/providers/${key}`, {
      token,
      method: "PATCH",
      body: patch,
    }),
};
