"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import { outreachApi, type OutreachMessage } from "@/lib/api/outreach";
import { useAuth } from "@/lib/auth";

const TYPE_LABEL: Record<string, string> = {
  cold_email: "Cold email",
  linkedin_request: "LinkedIn request",
  follow_up_1: "Follow-up 1",
  follow_up_2: "Follow-up 2",
  reply_draft: "Reply draft",
};

export default function OutreachPage() {
  const { token } = useAuth();
  const qc = useQueryClient();
  const [onlyReview, setOnlyReview] = useState(true);

  const messages = useQuery({
    queryKey: ["outreach", { onlyReview }],
    queryFn: () =>
      outreachApi.list(token, {
        status: "draft",
        page_size: 100,
        ...(onlyReview ? { needs_review: true } : {}),
      }),
    enabled: Boolean(token),
  });

  const approve = useMutation({
    mutationFn: (id: string) => outreachApi.approve(token, id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["outreach"] }),
  });
  const reject = useMutation({
    mutationFn: (id: string) => outreachApi.reject(token, id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["outreach"] }),
  });

  const rows: OutreachMessage[] = messages.data ?? [];

  return (
    <AppShell>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Outreach drafts</h1>
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          <input
            type="checkbox"
            checked={onlyReview}
            onChange={(e) => setOnlyReview(e.target.checked)}
          />
          Needs attention only
        </label>
      </div>

      {!messages.isLoading && rows.length === 0 ? (
        <EmptyState>{onlyReview ? "No low-score drafts — nice." : "No draft messages."}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Type</Th>
              <Th>Score</Th>
              <Th>Subject / preview</Th>
              <Th>Company</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.id}>
                <Td>{TYPE_LABEL[m.type] ?? m.type}</Td>
                <Td>
                  <Badge
                    className={
                      m.needs_review
                        ? "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400"
                        : ""
                    }
                  >
                    {m.personalization_score ?? "—"}
                  </Badge>
                </Td>
                <Td className="max-w-md truncate text-muted-foreground">
                  {m.subject ? `${m.subject} — ` : ""}
                  {m.body.slice(0, 120)}
                </Td>
                <Td>
                  <Link href={`/companies/${m.company_id}`} className="hover:underline">
                    open
                  </Link>
                </Td>
                <Td className="whitespace-nowrap text-right">
                  <button
                    className="text-xs text-muted-foreground hover:text-foreground"
                    onClick={() => approve.mutate(m.id)}
                    disabled={approve.isPending}
                  >
                    Approve
                  </button>
                  <button
                    className="ml-3 text-xs text-red-500 hover:underline"
                    onClick={() => reject.mutate(m.id)}
                    disabled={reject.isPending}
                  >
                    Reject
                  </button>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </AppShell>
  );
}
