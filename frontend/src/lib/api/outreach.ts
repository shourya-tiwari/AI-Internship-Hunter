/** Client for outreach messages + resumes (see docs/API_SPEC.md 4.5, M5). */

import { apiData, ApiError, type ProblemDetail } from "@/lib/api";

const BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export type OutreachType = "cold_email" | "linkedin_request" | "follow_up_1" | "follow_up_2";
export type MessageStatus = "draft" | "approved" | "rejected" | "superseded" | "sent";

export interface ScoreCheck {
  label: string;
  passed: boolean;
}

export interface OutreachMessage {
  id: string;
  company_id: string;
  contact_id: string | null;
  type: OutreachType | "reply_draft";
  channel: "email" | "linkedin";
  parent_message_id: string | null;
  status: MessageStatus;
  subject: string | null;
  body: string;
  resume_id: string | null;
  personalization_score: number | null;
  score_breakdown: { checks?: ScoreCheck[]; notes?: string };
  generations: Record<string, unknown>[];
  needs_review: boolean;
  model: string | null;
  prompt_version: string | null;
  edited_by_user: boolean;
  reject_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface Resume {
  id: string;
  key: string;
  label: string;
  file_name: string;
  content_type: string | null;
  size_bytes: number | null;
  tags: string[];
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

export const RESUME_KEYS = ["llm", "robotics", "cv", "nlp", "backend", "ml-infra", "general"];

export const outreachApi = {
  list: (token: string | null, params: Record<string, string | number | boolean> = {}) =>
    apiData<OutreachMessage[]>(`/api/v1/outreach?${new URLSearchParams(params as never)}`, {
      token,
    }),
  get: (token: string | null, id: string) =>
    apiData<OutreachMessage>(`/api/v1/outreach/${id}`, { token }),
  patch: (
    token: string | null,
    id: string,
    body: { subject?: string; body?: string; resume_id?: string | null },
  ) => apiData<OutreachMessage>(`/api/v1/outreach/${id}`, { token, method: "PATCH", body }),
  regenerate: (token: string | null, id: string, instructions?: string) =>
    apiData<OutreachMessage>(`/api/v1/outreach/${id}/regenerate`, {
      token,
      method: "POST",
      body: { instructions: instructions || null },
    }),
  approve: (token: string | null, id: string) =>
    apiData<{ message: OutreachMessage; queue: { id: string; status: string } | null }>(
      `/api/v1/outreach/${id}/approve`,
      { token, method: "POST" },
    ),
  reject: (token: string | null, id: string, reason?: string) =>
    apiData<OutreachMessage>(`/api/v1/outreach/${id}/reject`, {
      token,
      method: "POST",
      body: { reason: reason || null },
    }),
  triggerGen: (token: string | null, companyId?: string) =>
    apiData<{ run_id: string; kind: string; status: string }>(
      "/api/v1/pipeline/stages/outreach-gen:run",
      { token, method: "POST", body: { params: companyId ? { company_ids: [companyId] } : {} } },
    ),
};

export const resumesApi = {
  list: (token: string | null) => apiData<Resume[]>("/api/v1/resumes", { token }),
  remove: (token: string | null, id: string) =>
    apiData<void>(`/api/v1/resumes/${id}`, { token, method: "DELETE" }),
  async upload(
    token: string | null,
    input: { file: File; key: string; label: string; tags: string; is_default: boolean },
  ): Promise<Resume> {
    const form = new FormData();
    form.set("file", input.file);
    form.set("key", input.key);
    form.set("label", input.label);
    form.set("tags", input.tags);
    form.set("is_default", String(input.is_default));
    const resp = await fetch(`${BASE_URL}/api/v1/resumes`, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    });
    if (!resp.ok) {
      let problem: ProblemDetail | null = null;
      try {
        problem = (await resp.json()) as ProblemDetail;
      } catch {
        problem = null;
      }
      throw new ApiError(resp.status, problem);
    }
    return ((await resp.json()) as { data: Resume }).data;
  },
};
