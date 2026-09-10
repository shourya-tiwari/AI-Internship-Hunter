/** Client for conversation threads + outreach analytics (docs/API_SPEC.md 4.7 / 4.9, M8). */

import { apiData } from "@/lib/api";

export type ThreadStatus = "active" | "awaiting_reply" | "replied" | "closed";

export interface Thread {
  id: string;
  company_id: string;
  contact_id: string | null;
  gmail_thread_id: string;
  subject: string | null;
  status: ThreadStatus;
  sentiment: string;
  followups_sent: number;
  max_followups: number;
  next_followup_at: string | null;
  last_inbound_at: string | null;
  last_outbound_at: string | null;
  closed_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface TimelineEntry {
  kind: "outbound" | "inbound";
  at: string;
  type: string;
  status: string | null;
  subject: string | null;
  body: string | null;
  intent: string | null;
  is_auto_reply: boolean | null;
}

export interface ThreadDetail extends Thread {
  timeline: TimelineEntry[];
  reply_draft_id: string | null;
}

export interface OutreachAnalytics {
  period_days: number;
  sent: number;
  delivered: number;
  bounced: number;
  replies: number;
  threads_replied: number;
  followups_sent: number;
  reply_rate: number;
  bounce_rate: number;
  follow_up_rate: number;
  by_day: { date: string; sent: number; bounced: number; replied: number }[];
}

const qs = (p: Record<string, string | number>) => new URLSearchParams(p as never);

export const threadsApi = {
  list: (token: string | null, params: Record<string, string | number> = {}) =>
    apiData<Thread[]>(`/api/v1/threads?${qs(params)}`, { token }),
  get: (token: string | null, id: string) =>
    apiData<ThreadDetail>(`/api/v1/threads/${id}`, { token }),
  patch: (token: string | null, id: string, body: Record<string, unknown>) =>
    apiData<Thread>(`/api/v1/threads/${id}`, { token, method: "PATCH", body }),
  draftReply: (token: string | null, id: string) =>
    apiData<{ id: string; type: string; body: string }>(`/api/v1/threads/${id}/draft-reply`, {
      token,
      method: "POST",
    }),
  resumeQueue: (token: string | null, id: string) =>
    apiData<{ thread: Thread; affected: number }>(`/api/v1/threads/${id}/resume-queue`, {
      token,
      method: "POST",
    }),
  cancelQueue: (token: string | null, id: string) =>
    apiData<{ thread: Thread; affected: number }>(`/api/v1/threads/${id}/cancel-queue`, {
      token,
      method: "POST",
    }),
};

export const outreachAnalyticsApi = {
  get: (token: string | null, days = 30) =>
    apiData<OutreachAnalytics>(`/api/v1/analytics/outreach?days=${days}`, { token }),
};
