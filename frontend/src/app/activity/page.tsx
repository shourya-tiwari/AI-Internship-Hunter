"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Badge, EmptyState } from "@/components/ui/misc";
import { analyticsApi } from "@/lib/api/analytics";
import { useAuth } from "@/lib/auth";

export default function ActivityPage() {
  const { token } = useAuth();
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [applied, setApplied] = useState({ q: "", type: "" });

  const eventTypes = useQuery({
    queryKey: ["event-types"],
    queryFn: () => analyticsApi.eventTypes(token),
    enabled: Boolean(token),
  });

  const timeline = useInfiniteQuery({
    queryKey: ["timeline", applied],
    enabled: Boolean(token),
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      analyticsApi.timeline(token, {
        q: applied.q || undefined,
        type: applied.type ? [applied.type] : undefined,
        cursor: pageParam,
        limit: 50,
      }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });

  const rows = timeline.data?.pages.flatMap((p) => p.data) ?? [];

  return (
    <AppShell>
      <header className="mb-6">
        <h1 className="text-xl font-semibold">Activity timeline</h1>
        <p className="text-sm text-muted-foreground">
          Every pipeline event, newest first — searchable full-text.
        </p>
      </header>

      <form
        className="mb-4 flex gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setApplied({ q, type });
        }}
      >
        <Input
          placeholder="Search title / summary…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          className="max-w-sm"
        />
        <Select
          className="w-56"
          value={type}
          placeholder="All event types"
          options={eventTypes.data ?? []}
          onChange={(e) => setType(e.target.value)}
        />
        <Button type="submit">Search</Button>
      </form>

      {rows.length === 0 && !timeline.isLoading && <EmptyState>No activity matches.</EmptyState>}

      <ol className="space-y-2">
        {rows.map((r) => (
          <li key={r.id} className="flex gap-3 rounded-md border border-border p-3 text-sm">
            <span className="w-40 shrink-0 whitespace-nowrap text-muted-foreground">
              {new Date(r.occurred_at).toLocaleString()}
            </span>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <Badge className="font-mono text-[10px]">{r.type}</Badge>
                <span className="font-medium">{r.title}</span>
              </div>
              {r.summary && <p className="mt-0.5 text-muted-foreground">{r.summary}</p>}
            </div>
          </li>
        ))}
      </ol>

      {timeline.hasNextPage && (
        <div className="mt-4">
          <Button
            variant="outline"
            onClick={() => timeline.fetchNextPage()}
            disabled={timeline.isFetchingNextPage}
          >
            {timeline.isFetchingNextPage ? "Loading…" : "Load more"}
          </Button>
        </div>
      )}
    </AppShell>
  );
}
