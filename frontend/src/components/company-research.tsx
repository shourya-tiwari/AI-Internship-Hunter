"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Badge, EmptyState } from "@/components/ui/misc";
import { ApiError } from "@/lib/api";
import { pipelineApi } from "@/lib/api/pipeline";
import { researchApi, type CompanyResearch } from "@/lib/api/research";
import { useAuth } from "@/lib/auth";

const SECTION_LABELS: Record<string, string> = {
  overview: "Overview",
  technical: "Technical",
  hiring_intel: "Hiring intel",
  business_intel: "Business intel",
  candidate_fit: "Candidate fit",
};

function Value({ value }: { value: unknown }) {
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-muted-foreground">—</span>;
    return (
      <ul className="list-inside list-disc space-y-0.5">
        {value.map((v, i) => (
          <li key={i}>{String(v)}</li>
        ))}
      </ul>
    );
  }
  if (value === null || value === undefined || value === "") {
    return <span className="text-muted-foreground">—</span>;
  }
  return <span>{String(value)}</span>;
}

function Section({ title, data }: { title: string; data: Record<string, unknown> }) {
  const entries = Object.entries(data ?? {});
  return (
    <Card>
      <CardTitle>{title}</CardTitle>
      <dl className="mt-2 space-y-2 text-sm">
        {entries.length === 0 && <p className="text-muted-foreground">Not generated.</p>}
        {entries.map(([key, val]) => (
          <div key={key}>
            <dt className="text-xs uppercase tracking-wide text-muted-foreground">
              {key.replace(/_/g, " ")}
            </dt>
            <dd>
              <Value value={val} />
            </dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

export function CompanyResearchPanel({ companyId }: { companyId: string }) {
  const { token } = useAuth();
  const qc = useQueryClient();
  const [showHistory, setShowHistory] = useState(false);
  const [runId, setRunId] = useState<string | null>(null);

  const research = useQuery({
    queryKey: ["company", companyId, "research"],
    queryFn: () => researchApi.get(token, companyId),
    enabled: Boolean(token && companyId),
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
  });

  const history = useQuery({
    queryKey: ["company", companyId, "research-history"],
    queryFn: () => researchApi.history(token, companyId),
    enabled: Boolean(token && companyId && showHistory),
  });

  useQuery({
    queryKey: ["pipeline-run", runId],
    queryFn: () => pipelineApi.getRun(token, runId as string),
    enabled: Boolean(token && runId),
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      if (status && status !== "running") {
        setRunId(null);
        void qc.invalidateQueries({ queryKey: ["company", companyId] });
        return false;
      }
      return 2500;
    },
  });

  const trigger = useMutation({
    mutationFn: (force: boolean) => researchApi.trigger(token, companyId, force),
    onSuccess: (data) => setRunId(data.run_id),
  });

  const notFound = research.error instanceof ApiError && research.error.status === 404;
  const data: CompanyResearch | undefined = research.data;
  const running = Boolean(runId) || trigger.isPending;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          {data && (
            <>
              <Badge>{data.model}</Badge>
              <Badge>{data.prompt_version}</Badge>
              {data.cost_usd != null && <Badge>${data.cost_usd.toFixed(4)}</Badge>}
              {data.confidence != null && (
                <Badge>confidence {Math.round(data.confidence * 100)}%</Badge>
              )}
              <span>generated {new Date(data.generated_at).toLocaleString()}</span>
            </>
          )}
        </div>
        <Button onClick={() => trigger.mutate(Boolean(data))} disabled={running}>
          {running ? "Researching…" : data ? "Regenerate" : "Run research"}
        </Button>
      </div>

      {notFound && !data && (
        <EmptyState>
          No research yet. Click <strong>Run research</strong> to generate a grounded briefing.
        </EmptyState>
      )}

      {data && (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            {Object.entries(SECTION_LABELS).map(([key, label]) => (
              <Section
                key={key}
                title={label}
                data={data[key as keyof CompanyResearch] as Record<string, unknown>}
              />
            ))}
          </div>

          <Card>
            <CardTitle>Why this company</CardTitle>
            <ul className="mt-2 list-inside list-disc space-y-1 text-sm">
              {(data.why_this_company.bullets ?? []).map((b, i) => (
                <li key={i}>{b}</li>
              ))}
              {(data.why_this_company.bullets ?? []).length === 0 && (
                <li className="text-muted-foreground">Not generated.</li>
              )}
            </ul>
          </Card>

          <Card>
            <CardTitle>Sources</CardTitle>
            <ul className="mt-2 space-y-1 text-sm">
              {data.sources.length === 0 && <li className="text-muted-foreground">None cited.</li>}
              {data.sources.map((s, i) => (
                <li key={i}>
                  <a href={s.url} target="_blank" rel="noreferrer" className="hover:underline">
                    {s.title || s.url}
                  </a>
                  <span className="text-muted-foreground"> — {s.used_for}</span>
                </li>
              ))}
            </ul>
          </Card>

          <div>
            <button
              className="text-xs text-muted-foreground hover:text-foreground"
              onClick={() => setShowHistory((v) => !v)}
            >
              {showHistory ? "Hide history" : "Show research history"}
            </button>
            {showHistory && (
              <ul className="mt-2 space-y-1 text-sm">
                {(history.data ?? []).length === 0 && (
                  <li className="text-muted-foreground">No previous versions.</li>
                )}
                {(history.data ?? []).map((v) => (
                  <li key={v.id} className="flex gap-3">
                    <Badge>{v.prompt_version}</Badge>
                    <span>{new Date(v.generated_at).toLocaleString()}</span>
                    <span className="text-muted-foreground">
                      superseded {new Date(v.superseded_at).toLocaleDateString()}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </div>
  );
}
