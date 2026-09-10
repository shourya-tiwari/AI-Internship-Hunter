/** Client for smart notifications (API_SPEC.md 4.13, M9). */

import { apiData } from "@/lib/api";

export type NotificationChannel = "telegram" | "discord" | "email";
export type NotificationStatus = "pending" | "sent" | "retrying" | "failed" | "skipped";

export interface Notification {
  id: string;
  event_type: string;
  channel: NotificationChannel;
  title: string;
  body: string;
  url: string | null;
  payload: Record<string, unknown>;
  status: NotificationStatus;
  attempts: number;
  max_attempts: number;
  next_attempt_at: string | null;
  last_error: string | null;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TestResult {
  channel: NotificationChannel;
  delivered: boolean;
  error: string | null;
}

export const NOTIFICATION_CHANNELS: NotificationChannel[] = ["telegram", "discord", "email"];
export const NOTIFICATION_STATUSES: NotificationStatus[] = [
  "pending",
  "sent",
  "retrying",
  "failed",
  "skipped",
];

const qs = (p: Record<string, string | number | undefined>) => {
  const out = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== "") out.set(k, String(v));
  return out.toString();
};

export const notificationsApi = {
  list: (
    token: string | null,
    params: { status?: string; channel?: string; event_type?: string; page?: number } = {},
  ) => apiData<Notification[]>(`/api/v1/notifications?${qs(params)}`, { token }),
  get: (token: string | null, id: string) =>
    apiData<Notification>(`/api/v1/notifications/${id}`, { token }),
  retry: (token: string | null, id: string) =>
    apiData<Notification>(`/api/v1/notifications/${id}/retry`, { token, method: "POST" }),
  resend: (token: string | null, id: string) =>
    apiData<Notification>(`/api/v1/notifications/${id}/resend`, { token, method: "POST" }),
  test: (token: string | null, channel: NotificationChannel) =>
    apiData<TestResult>(`/api/v1/notifications:test`, {
      token,
      method: "POST",
      body: { channel },
    }),
};
