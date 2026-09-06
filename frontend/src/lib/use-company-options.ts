"use client";

import { useQuery } from "@tanstack/react-query";

import { companiesApi } from "@/lib/api/resources";
import { useAuth } from "@/lib/auth";

/** Companies as `{value,label}` options for a select (first 200, newest first). */
export function useCompanyOptions() {
  const { token } = useAuth();
  const query = useQuery({
    queryKey: ["company-options"],
    queryFn: () => companiesApi.list(token, { page_size: 200, sort: "name" }),
    enabled: Boolean(token),
  });
  const options = (query.data?.data ?? []).map((c) => ({ value: c.id, label: c.name }));
  return { options, isLoading: query.isLoading };
}
