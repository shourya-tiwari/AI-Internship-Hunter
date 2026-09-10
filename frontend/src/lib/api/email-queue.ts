/** Client for the email-queue + Gmail-connect API (see docs/API_SPEC.md 4.6 / 4.10, M6). */

import { apiData } from "@/lib/api";

import type { Page } from "./types";

export type QueueStatus =
  | "waiting_approval"
  | "waiting_cooldown"
  | "scheduled"
  | "sending"
  | "sent"
  | "failed"
  | "cancelled"
  | "replied"
  | "followup_due"
  | "closed";

export interface EmailQueueRow {
  id: string;
  outreach_message_id: string;
  company_id: string;
  contact_id: string | null;
  to_email: string;
  mode: "manual" | "bulk";
  status: QueueStatus;
  priority: number;
  scheduled_for: string | null;
  cooldown_reason: string | null;
  force_send: boolean;
  attempts: number;
  max_attempts: number;
  gmail_thread_id: string | null;
  gmail_message_id: string | null;
  sent_at: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface EmailEvent {
  id: string;
  type: string;
  payload: Record<string, unknown>;
  occurred_at: string;
}

export interface EmailQueueDetail extends EmailQueueRow {
  events: EmailEvent[];
  message: {
    id: string;
    type: string;
    subject: string | null;
    body: string;
    resume_key: string | null;
    personalization_score: number | null;
  } | null;
}

export interface QueueStatusSummary {
  global_paused: boolean;
  sent_today: number;
  daily_cap: number;
  effective_daily_cap: number;
  sent_this_hour: number;
  hourly_cap: number;
  window: { start?: string; end?: string; timezone?: string };
  within_window: boolean;
  next_send_at: string | null;
  gmail_connected: boolean;
  counts_by_status: Record<string, number>;
}

export interface GmailConnection {
  connected: boolean;
  email_address: string | null;
  scope: string | null;
  expires_at: string | null;
  sending_domain_ok: boolean;
}

const qs = (params: Record<string, string | number>) => new URLSearchParams(params as never);

export const emailQueueApi = {
  list: (token: string | null, params: Record<string, string | number> = {}) =>
    apiData<Page<EmailQueueRow>["data"]>(`/api/v1/email-queue?${qs(params)}`, { token }),
  get: (token: string | null, id: string) =>
    apiData<EmailQueueDetail>(`/api/v1/email-queue/${id}`, { token }),
  status: (token: string | null) =>
    apiData<QueueStatusSummary>("/api/v1/email-queue/status", { token }),
  pause: (token: string | null) =>
    apiData<QueueStatusSummary>("/api/v1/email-queue/pause", { token, method: "POST" }),
  resume: (token: string | null) =>
    apiData<QueueStatusSummary>("/api/v1/email-queue/resume", { token, method: "POST" }),
  approve: (token: string | null, id: string) =>
    apiData<EmailQueueRow>(`/api/v1/email-queue/${id}/approve`, { token, method: "POST" }),
  sendNow: (token: string | null, id: string) =>
    apiData<EmailQueueRow>(`/api/v1/email-queue/${id}/send-now`, { token, method: "POST" }),
  retry: (token: string | null, id: string) =>
    apiData<EmailQueueRow>(`/api/v1/email-queue/${id}/retry`, { token, method: "POST" }),
  cancel: (token: string | null, id: string, reason?: string) =>
    apiData<EmailQueueRow>(`/api/v1/email-queue/${id}/cancel`, {
      token,
      method: "POST",
      body: { reason: reason || null },
    }),
  reschedule: (
    token: string | null,
    id: string,
    body: { scheduled_for?: string | null; priority?: number },
  ) => apiData<EmailQueueRow>(`/api/v1/email-queue/${id}`, { token, method: "PATCH", body }),
  bulkEnqueue: (token: string | null, dry_run: boolean, company_ids?: string[]) =>
    apiData<{
      selected: number;
      scheduled: number;
      deferred: number;
      dry_run: boolean;
      preview: {
        outreach_message_id: string;
        company_id: string;
        scheduled_for: string;
        status: string;
        cooldown_reason: string | null;
      }[];
    }>("/api/v1/email-queue/bulk-enqueue", {
      token,
      method: "POST",
      body: { dry_run, company_ids: company_ids ?? null },
    }),
  reorder: (token: string | null, ordered_ids: string[]) =>
    apiData<EmailQueueRow[]>("/api/v1/email-queue/reorder", {
      token,
      method: "POST",
      body: { ordered_ids },
    }),
};

export const gmailApi = {
  status: (token: string | null) => apiData<GmailConnection>("/api/v1/gmail/status", { token }),
  oauthUrl: (token: string | null) =>
    apiData<{ authorization_url: string; state: string }>("/api/v1/gmail/oauth-url", { token }),
  connect: (token: string | null, code: string, state?: string) =>
    apiData<GmailConnection>("/api/v1/gmail/connect", {
      token,
      method: "POST",
      body: { code, state: state || null },
    }),
  disconnect: (token: string | null) =>
    apiData<GmailConnection>("/api/v1/gmail/disconnect", { token, method: "POST" }),
};
