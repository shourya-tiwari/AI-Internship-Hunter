"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Badge, EmptyState } from "@/components/ui/misc";
import { pipelineApi } from "@/lib/api/pipeline";
import { outreachApi, resumesApi, type OutreachMessage } from "@/lib/api/outreach";
import { useAuth } from "@/lib/auth";

const TYPE_LABEL: Record<string, string> = {
  cold_email: "Cold email",
  linkedin_request: "LinkedIn request",
  follow_up_1: "Follow-up 1",
  follow_up_2: "Follow-up 2",
  reply_draft: "Reply draft",
};

function ScoreBadge({ score, needsReview }: { score: number | null; needsReview: boolean }) {
  if (score == null) return <Badge>unscored</Badge>;
  const cls = needsReview
    ? "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400"
    : "border-green-500/40 bg-green-500/10 text-green-600 dark:text-green-400";
  return <Badge className={cls}>score {score}</Badge>;
}

function MessageCard({ msg, onChange }: { msg: OutreachMessage; onChange: () => void }) {
  const { token } = useAuth();
  const [editing, setEditing] = useState(false);
  const [body, setBody] = useState(msg.body);
  const [subject, setSubject] = useState(msg.subject ?? "");
  const [instructions, setInstructions] = useState("");

  const save = useMutation({
    mutationFn: () => outreachApi.patch(token, msg.id, { subject, body }),
    onSuccess: () => {
      setEditing(false);
      onChange();
    },
  });
  const regen = useMutation({
    mutationFn: () => outreachApi.regenerate(token, msg.id, instructions),
    onSuccess: () => {
      setInstructions("");
      onChange();
    },
  });
  const approve = useMutation({
    mutationFn: () => outreachApi.approve(token, msg.id),
    onSuccess: onChange,
  });
  const reject = useMutation({
    mutationFn: () => outreachApi.reject(token, msg.id),
    onSuccess: onChange,
  });

  const checks = msg.score_breakdown.checks ?? [];
  const terminal =
    msg.status === "rejected" || msg.status === "superseded" || msg.status === "sent";
  const busy = save.isPending || regen.isPending || approve.isPending || reject.isPending;

  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div>
          <CardTitle>{TYPE_LABEL[msg.type] ?? msg.type}</CardTitle>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <Badge>{msg.status}</Badge>
            <ScoreBadge score={msg.personalization_score} needsReview={msg.needs_review} />
            {msg.edited_by_user && <Badge>edited</Badge>}
            {msg.model && <span>{msg.model}</span>}
          </div>
        </div>
        {!terminal && (
          <div className="flex flex-shrink-0 gap-2">
            {msg.status === "draft" && (
              <Button variant="outline" onClick={() => approve.mutate()} disabled={busy}>
                Approve
              </Button>
            )}
            <Button
              variant="outline"
              className="text-red-500"
              onClick={() => reject.mutate()}
              disabled={busy}
            >
              Reject
            </Button>
          </div>
        )}
      </div>

      {editing ? (
        <div className="mt-3 space-y-2">
          {msg.channel === "email" && (
            <input
              className="w-full rounded border border-border bg-background px-2 py-1 text-sm"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="Subject"
            />
          )}
          <textarea
            className="min-h-[160px] w-full rounded border border-border bg-background px-2 py-1 text-sm"
            value={body}
            onChange={(e) => setBody(e.target.value)}
          />
          <div className="flex gap-2">
            <Button onClick={() => save.mutate()} disabled={save.isPending}>
              Save
            </Button>
            <Button variant="outline" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="mt-3 whitespace-pre-wrap text-sm">
          {msg.subject && <p className="mb-2 font-medium">{msg.subject}</p>}
          {msg.body}
        </div>
      )}

      {checks.length > 0 && (
        <ul className="mt-3 grid gap-1 text-xs sm:grid-cols-2">
          {checks.map((c, i) => (
            <li
              key={i}
              className={
                c.passed
                  ? "text-green-600 dark:text-green-400"
                  : "text-amber-600 dark:text-amber-400"
              }
            >
              {c.passed ? "✓" : "✗"} {c.label.replace(/_/g, " ")}
            </li>
          ))}
        </ul>
      )}
      {msg.score_breakdown.notes && (
        <p className="mt-2 text-xs text-muted-foreground">{msg.score_breakdown.notes}</p>
      )}

      {!terminal && !editing && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => setEditing(true)}>
            Edit
          </Button>
          <input
            className="flex-1 rounded border border-border bg-background px-2 py-1 text-xs"
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            placeholder="Regenerate with instructions (optional)…"
          />
          <Button variant="outline" onClick={() => regen.mutate()} disabled={regen.isPending}>
            {regen.isPending ? "Regenerating…" : "Regenerate"}
          </Button>
        </div>
      )}
    </Card>
  );
}

export function OutreachPanel({ companyId }: { companyId: string }) {
  const { token } = useAuth();
  const qc = useQueryClient();
  const [runId, setRunId] = useState<string | null>(null);

  const messages = useQuery({
    queryKey: ["company", companyId, "outreach"],
    queryFn: () => outreachApi.list(token, { company_id: companyId, page_size: 100 }),
    enabled: Boolean(token && companyId),
  });
  const resumes = useQuery({
    queryKey: ["resumes"],
    queryFn: () => resumesApi.list(token),
    enabled: Boolean(token),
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

  const generate = useMutation({
    mutationFn: () => outreachApi.triggerGen(token, companyId),
    onSuccess: (data) => setRunId(data.run_id),
  });

  const rows = messages.data ?? [];
  const active = rows.filter((m) => m.status === "draft" || m.status === "approved");
  const running = Boolean(runId) || generate.isPending;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <p className="text-xs text-muted-foreground">
          {(resumes.data ?? []).length === 0
            ? "No resumes uploaded — the matcher will attach nothing until you add one."
            : `${(resumes.data ?? []).length} resume(s) available to the matcher.`}
        </p>
        <Button onClick={() => generate.mutate()} disabled={running}>
          {running ? "Generating…" : "Generate outreach"}
        </Button>
      </div>

      {!messages.isLoading && active.length === 0 ? (
        <EmptyState>
          No drafts yet. A verified engineering decision-maker is required — then click{" "}
          <strong>Generate outreach</strong>.
        </EmptyState>
      ) : (
        <div className="grid gap-4">
          {active.map((m) => (
            <MessageCard key={m.id} msg={m} onChange={() => void messages.refetch()} />
          ))}
        </div>
      )}
    </div>
  );
}
