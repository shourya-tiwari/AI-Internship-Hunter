/** Client for the ops / admin API (docs/API_SPEC.md 4.14, M11). */

import { apiData } from "@/lib/api";

export interface DeadLetter {
  id: string;
  task_name: string;
  task_id: string | null;
  task_args: unknown[];
  task_kwargs: Record<string, unknown>;
  error: string;
  retries: number;
  status: string;
  correlation_id: string | null;
  created_at: string;
  handled_at: string | null;
}

export interface Diagnostics {
  version: string;
  queue_depth: Record<string, number>;
  queue_total: number;
  emails_sent_1h: number;
  emails_sent_24h: number;
  ai_spend_usd_mtd: number;
  notifications_failed_24h: number;
  notifications_pending: number;
  pipeline_failures_24h: number;
  dead_letter_pending: number;
  circuit_breakers: { name: string; state: string; trips: number }[];
}

export const opsApi = {
  deadLetters: (token: string | null, status?: string) =>
    apiData<DeadLetter[]>(`/api/v1/admin/dead-letters${status ? `?status=${status}` : ""}`, {
      token,
    }),
  requeue: (token: string | null, id: string) =>
    apiData<{ requeued: string }>(`/api/v1/admin/dead-letters/${id}/requeue`, {
      token,
      method: "POST",
    }),
  discard: (token: string | null, id: string) =>
    apiData<undefined>(`/api/v1/admin/dead-letters/${id}`, { token, method: "DELETE" }),
  diagnostics: (token: string | null) =>
    apiData<Diagnostics>("/api/v1/admin/diagnostics", { token }),
};
