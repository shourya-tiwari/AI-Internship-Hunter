/** Resource clients for companies, contacts, jobs. */

import { apiData, apiFetch } from "@/lib/api";

import type { Company, Contact, Job, Page } from "./types";

export type Query = Record<string, string | number | boolean | null | undefined>;

function qs(params: Query): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const s = search.toString();
  return s ? `?${s}` : "";
}

interface ResourceClient<T> {
  list: (token: string | null, params?: Query) => Promise<Page<T>>;
  get: (token: string | null, id: string) => Promise<T>;
  create: (token: string | null, body: unknown) => Promise<T>;
  update: (token: string | null, id: string, body: unknown) => Promise<T>;
  remove: (token: string | null, id: string, params?: Query) => Promise<void>;
}

function makeClient<T>(base: string): ResourceClient<T> {
  return {
    list: (token, params = {}) => apiFetch<Page<T>>(`${base}${qs(params)}`, { token }),
    get: (token, id) => apiData<T>(`${base}/${id}`, { token }),
    create: (token, body) => apiData<T>(base, { token, method: "POST", body }),
    update: (token, id, body) => apiData<T>(`${base}/${id}`, { token, method: "PATCH", body }),
    remove: (token, id, params = {}) =>
      apiFetch<void>(`${base}/${id}${qs(params)}`, { token, method: "DELETE" }),
  };
}

export const companiesApi = makeClient<Company>("/api/v1/companies");
export const contactsApi = makeClient<Contact>("/api/v1/contacts");
export const jobsApi = makeClient<Job>("/api/v1/jobs");

export function companyContacts(
  token: string | null,
  companyId: string,
  params: Query = {},
): Promise<Page<Contact>> {
  return apiFetch<Page<Contact>>(
    `/api/v1/companies/${companyId}/contacts${qs(params)}`,
    { token },
  );
}

export function companyJobs(
  token: string | null,
  companyId: string,
  params: Query = {},
): Promise<Page<Job>> {
  return apiFetch<Page<Job>>(`/api/v1/companies/${companyId}/jobs${qs(params)}`, { token });
}
