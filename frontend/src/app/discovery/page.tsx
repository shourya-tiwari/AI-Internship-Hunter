"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Pagination } from "@/components/pagination";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import { pipelineApi, type PipelineRun } from "@/lib/api/pipeline";
import { useAuth } from "@/lib/auth";

const STATUS_TONE: Record<string, string> = {
  success: "bg-green-100 text-green-800",
  partial: "bg-amber-100 text-amber-800",
  failed: "bg-red-100 text-red-700",
  running: "bg-blue-100 text-blue-800",
  cancelled: "bg-muted text-muted-foreground",
};

function num(stats: Record<string, unknown>, key: string): string {
  const v = stats[key];
  return typeof v === "number" ? String(v) : "—";
}

export default function DiscoveryPage() {
  const { token } = useAuth();
  const [page, setPage] = useState(1);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [triggering, setTriggering] = useState(false);

  const runs = useQuery({
    queryKey: ["pipeline-runs", page],
    queryFn: () => pipelineApi.listRuns(token, { page, page_size: 15 }),
    enabled: Boolean(token),
    refetchInterval: (q) => (q.state.data?.data.some((r) => r.status === "running") ? 4000 : false),
  });

  async function trigger() {
    setTriggering(true);
    try {
      await pipelineApi.triggerDiscovery(token);
      await runs.refetch();
    } finally {
      setTriggering(false);
    }
  }

  const rows = runs.data?.data ?? [];

  return (
    <AppShell>
      <header className="mb-6 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Discovery runs</h1>
        <Button onClick={trigger} disabled={triggering}>
          {triggering ? "Starting…" : "Run discovery now"}
        </Button>
      </header>

      {rows.length === 0 && !runs.isLoading ? (
        <EmptyState>No discovery runs yet.</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Started</Th>
              <Th>Trigger</Th>
              <Th>Status</Th>
              <Th>New</Th>
              <Th>Jobs</Th>
              <Th>Dupes</Th>
              <Th>Providers</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rows.map((run: PipelineRun) => (
              <RunRows
                key={run.id}
                run={run}
                expanded={expanded === run.id}
                onToggle={() => setExpanded(expanded === run.id ? null : run.id)}
              />
            ))}
          </tbody>
        </Table>
      )}

      {runs.data && <Pagination meta={runs.data.meta} onPageChange={setPage} />}
    </AppShell>
  );
}

function RunRows({
  run,
  expanded,
  onToggle,
}: {
  run: PipelineRun;
  expanded: boolean;
  onToggle: () => void;
}) {
  return (
    <>
      <tr>
        <Td className="whitespace-nowrap">{new Date(run.started_at).toLocaleString()}</Td>
        <Td className="text-muted-foreground">{run.trigger}</Td>
        <Td>
          <Badge className={STATUS_TONE[run.status] ?? ""}>{run.status}</Badge>
        </Td>
        <Td>{num(run.stats, "companies_new")}</Td>
        <Td>{num(run.stats, "jobs_new")}</Td>
        <Td>{num(run.stats, "skipped_dupe")}</Td>
        <Td className="text-muted-foreground">
          {num(run.stats, "providers_ok")}/{num(run.stats, "providers_failed")} ok/fail
        </Td>
        <Td className="text-right">
          <button
            className="text-xs text-muted-foreground hover:text-foreground"
            onClick={onToggle}
          >
            {expanded ? "Hide" : "Stages"}
          </button>
        </Td>
      </tr>
      {expanded && (
        <tr>
          <td colSpan={8} className="bg-muted/30 px-6 py-3">
            {run.error && <p className="mb-2 text-sm text-red-600">{run.error}</p>}
            <ul className="space-y-1 text-sm">
              {run.stage_runs.map((s) => (
                <li key={s.id} className="flex items-center gap-3">
                  <Badge className={STATUS_TONE[s.status] ?? ""}>{s.status}</Badge>
                  <span className="font-mono">{s.name}</span>
                  <span className="text-muted-foreground">
                    {Object.entries(s.stats)
                      .map(([k, v]) => `${k}=${v}`)
                      .join("  ")}
                  </span>
                  {s.error && <span className="text-red-500">{s.error}</span>}
                </li>
              ))}
            </ul>
          </td>
        </tr>
      )}
    </>
  );
}
