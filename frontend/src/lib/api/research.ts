/** Client for company research + AI spend (see docs/API_SPEC.md 4.2 / 4.9, M3). */

import { apiData } from "@/lib/api";

export interface ResearchSource {
  url: string;
  title: string;
  used_for: string;
}

export interface CompanyResearch {
  id: string;
  company_id: string;
  model: string;
  prompt_version: string;
  overview: Record<string, unknown>;
  technical: Record<string, unknown>;
  hiring_intel: Record<string, unknown>;
  business_intel: Record<string, unknown>;
  candidate_fit: Record<string, unknown>;
  why_this_company: { bullets?: string[] } & Record<string, unknown>;
  sources: ResearchSource[];
  tokens_used: number | null;
  cost_usd: number | null;
  confidence: number | null;
  generated_at: string;
}

export interface CompanyResearchVersion extends CompanyResearch {
  superseded_at: string;
}

export interface AiSpend {
  month: string;
  budget_usd: number;
  spent_usd: number;
  remaining_usd: number;
  exceeded: boolean;
  calls: number;
  by_purpose: { purpose: string; cost_usd: number; calls: number }[];
  by_day: { date: string; cost_usd: number; calls: number }[];
}

export const researchApi = {
  get: (token: string | null, companyId: string) =>
    apiData<CompanyResearch>(`/api/v1/companies/${companyId}/research`, { token }),
  history: (token: string | null, companyId: string) =>
    apiData<CompanyResearchVersion[]>(`/api/v1/companies/${companyId}/research?history=true`, {
      token,
    }),
  trigger: (token: string | null, companyId: string, force = false) =>
    apiData<{ run_id: string; kind: string; status: string }>(
      `/api/v1/companies/${companyId}/research${force ? "?force=true" : ""}`,
      { token, method: "POST" },
    ),
  aiSpend: (token: string | null) => apiData<AiSpend>("/api/v1/analytics/ai-spend", { token }),
};
