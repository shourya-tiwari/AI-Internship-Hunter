"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";

import type { Query } from "@/lib/api/resources";
import { useAuth } from "@/lib/auth";
import type { Page } from "@/lib/api/types";

type Filters = Record<string, string | boolean | number | undefined>;

interface Options<T> {
  key: string;
  fetcher: (token: string | null, params?: Query) => Promise<Page<T>>;
  pageSize?: number;
  initialSort?: string;
}

/** Shared list-page state: search, filters, sort, pagination + a TanStack query. */
export function useResourceList<T>({ key, fetcher, pageSize = 20, initialSort }: Options<T>) {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<string | undefined>(initialSort);
  const [filters, setFilters] = useState<Filters>({});

  const params = useMemo(
    () => ({ page, page_size: pageSize, q: q || undefined, sort, ...filters }),
    [page, pageSize, q, sort, filters],
  );

  const query = useQuery({
    queryKey: [key, params],
    queryFn: () => fetcher(token, params),
    enabled: Boolean(token),
    placeholderData: keepPreviousData,
  });

  const setFilter = useCallback((name: string, value: Filters[string]) => {
    setPage(1);
    setFilters((f) => ({ ...f, [name]: value === "" ? undefined : value }));
  }, []);

  const search = useCallback((value: string) => {
    setPage(1);
    setQ(value);
  }, []);

  const invalidate = useCallback(
    () => queryClient.invalidateQueries({ queryKey: [key] }),
    [queryClient, key],
  );

  return {
    query,
    page,
    setPage,
    q,
    search,
    sort,
    setSort,
    filters,
    setFilter,
    invalidate,
    token,
  };
}
