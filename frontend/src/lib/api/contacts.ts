/** Client for the contact-discovery pipeline endpoints (see docs/API_SPEC.md 4.2 / 4.4, M4). */

import { apiData } from "@/lib/api";

import type { Contact } from "./types";

export const contactsPipelineApi = {
  discover: (token: string | null, companyId: string) =>
    apiData<{ run_id: string; kind: string; status: string }>(
      `/api/v1/companies/${companyId}/contacts:discover`,
      { token, method: "POST" },
    ),
  verifyEmail: (token: string | null, contactId: string) =>
    apiData<Contact>(`/api/v1/contacts/${contactId}/verify-email`, { token, method: "POST" }),
};
