/** Client for the operator dashboard, funnel, activity timeline + reports (API_SPEC.md 4.9, M10). */

import { apiData } from "@/lib/api";

const BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export interface DashboardSummary {
  pipeline: {
    runs_7d: Record<string, number>;
    failed_7d: number;
    last_run: { kind: string; status: string; at: string } | null;
  };
  companies: Record<string, number>;
  contacts: Record<string, number>;
  jobs: Record<string, number>;
  outreach: Record<string, number>;
  emails: Record<string, number>;
  replies: Record<string, number>;
  interviews: Record<string, number>;
  rates: { positive_reply_rate: number; reply_rate: number; bounce_rate: number };
  sending: {
    global_paused: boolean;
    sent_today: number;
    sent_this_hour: number;
    daily_cap: number;
    hourly_cap: number;
    within_window: boolean;
    next_send_at: string | null;
  };
  notifications: Record<string, number>;
}

export interface FunnelStage {
  stage: string;
  count: number;
  conversion_from_prev: number | null;
}

export interface ActivitySeries {
  granularity: string;
  companies: Record<string, number>;
  contacts: Record<string, number>;
  research: Record<string, number>;
  outreach: Record<string, number>;
  emails_sent: Record<string, number>;
  replies: Record<string, number>;
}

export interface TimelineRow {
  id: string;
  type: string;
  title: string;
  summary: string;
  entity_type: string | null;
  entity_id: string | null;
  occurred_at: string;
}

export interface TimelinePage {
  data: TimelineRow[];
  next_cursor: string | null;
}

export interface ReportRead {
  id: string;
  kind: string;
  period_key: string;
  stats: Record<string, unknown>;
  rendered_md: string;
  created_at: string;
  updated_at: string;
}

const qs = (p: Record<string, string | number | undefined>) => {
  const out = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== "") out.set(k, String(v));
  return out.toString();
};

export const analyticsApi = {
  dashboard: (token: string | null) =>
    apiData<DashboardSummary>("/api/v1/dashboard/summary", { token }),
  funnel: (token: string | null) => apiData<FunnelStage[]>("/api/v1/analytics/funnel", { token }),
  activity: (token: string | null, granularity = "day", buckets = 30) =>
    apiData<ActivitySeries>(`/api/v1/analytics/activity?${qs({ granularity, buckets })}`, {
      token,
    }),
  timeline: (
    token: string | null,
    params: { q?: string; type?: string[]; cursor?: string; limit?: number } = {},
  ) => {
    const search = new URLSearchParams();
    if (params.q) search.set("q", params.q);
    if (params.cursor) search.set("cursor", params.cursor);
    if (params.limit) search.set("limit", String(params.limit));
    for (const t of params.type ?? []) search.append("type", t);
    return apiData<TimelinePage>(`/api/v1/analytics/timeline?${search.toString()}`, { token });
  },
  discovery: (token: string | null) =>
    apiData<Record<string, unknown>>("/api/v1/analytics/discovery", { token }),
  research: (token: string | null) =>
    apiData<Record<string, unknown>>("/api/v1/analytics/research", { token }),
  queue: (token: string | null) =>
    apiData<Record<string, unknown>>("/api/v1/analytics/queue", { token }),
  gmail: (token: string | null) =>
    apiData<Record<string, unknown>>("/api/v1/analytics/gmail", { token }),
  eventTypes: (token: string | null) => apiData<string[]>("/api/v1/analytics/events", { token }),
  report: (token: string | null, kind: "daily" | "weekly" | "monthly") =>
    apiData<ReportRead>(`/api/v1/reports/${kind}`, { token }),
  exportUrl: (dataset: string) => `${BASE_URL}/api/v1/analytics/export?dataset=${dataset}`,
};

export const EXPORT_DATASETS = [
  "companies",
  "contacts",
  "jobs",
  "outreach",
  "email_queue",
  "email_events",
  "notifications",
  "activity",
] as const;
