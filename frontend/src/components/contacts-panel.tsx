"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import { contactsPipelineApi } from "@/lib/api/contacts";
import { pipelineApi } from "@/lib/api/pipeline";
import { companyContacts } from "@/lib/api/resources";
import type { Contact, EmailStatus, ReviewStatus } from "@/lib/api/types";
import { useAuth } from "@/lib/auth";

const EMAIL_STATUS_CLASS: Record<EmailStatus, string> = {
  verified: "border-green-500/40 bg-green-500/10 text-green-600 dark:text-green-400",
  guessed: "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400",
  risky: "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400",
  bounced: "border-red-500/40 bg-red-500/10 text-red-600 dark:text-red-400",
  unknown: "",
};

const REVIEW_CLASS: Record<ReviewStatus, string> = {
  ok: "",
  review_required: "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400",
  cleared: "border-green-500/40 bg-green-500/10 text-green-600 dark:text-green-400",
};

function ContactRow({ contact, onChange }: { contact: Contact; onChange: () => void }) {
  const { token } = useAuth();
  const [open, setOpen] = useState(false);
  const verify = useMutation({
    mutationFn: () => contactsPipelineApi.verifyEmail(token, contact.id),
    onSuccess: onChange,
  });

  return (
    <>
      <tr>
        <Td className="font-medium">
          {contact.full_name}
          {contact.is_decision_maker && <Badge className="ml-2">decision-maker</Badge>}
          {contact.review_status !== "ok" && (
            <Badge className={`ml-2 ${REVIEW_CLASS[contact.review_status]}`}>
              {contact.review_status.replace("_", " ")}
            </Badge>
          )}
        </Td>
        <Td className="text-muted-foreground">{contact.role_title ?? contact.role_category}</Td>
        <Td>
          {contact.email ? (
            <span className="font-mono text-xs">{contact.email}</span>
          ) : (
            <span className="text-muted-foreground">
              {contact.email_candidates.length > 0
                ? `${contact.email_candidates.length} unverified candidate(s)`
                : "—"}
            </span>
          )}
        </Td>
        <Td>
          <Badge className={EMAIL_STATUS_CLASS[contact.email_status]}>{contact.email_status}</Badge>
          {contact.email_confidence != null && (
            <span className="ml-2 text-xs text-muted-foreground">
              {Math.round(contact.email_confidence * 100)}%
            </span>
          )}
        </Td>
        <Td className="whitespace-nowrap text-right">
          <button
            className="text-xs text-muted-foreground hover:text-foreground"
            onClick={() => setOpen((v) => !v)}
          >
            {open ? "Hide" : "Details"}
          </button>
          <button
            className="ml-3 text-xs text-muted-foreground hover:text-foreground disabled:opacity-50"
            onClick={() => verify.mutate()}
            disabled={verify.isPending}
          >
            {verify.isPending ? "Verifying…" : "Verify email"}
          </button>
        </Td>
      </tr>
      {open && (
        <tr>
          <td colSpan={5} className="border-b border-border bg-muted/30 px-3 py-2 text-xs">
            <div className="grid gap-3 md:grid-cols-2">
              <div>
                <p className="mb-1 font-medium">Where we found them</p>
                <ul className="space-y-0.5">
                  {contact.provenance.length === 0 && (
                    <li className="text-muted-foreground">No provenance recorded.</li>
                  )}
                  {contact.provenance.map((p, i) => (
                    <li key={i}>
                      <span className="text-muted-foreground">{p.source_key}</span>
                      {p.url && (
                        <>
                          {" — "}
                          <a
                            href={p.url}
                            target="_blank"
                            rel="noreferrer"
                            className="hover:underline"
                          >
                            {p.url}
                          </a>
                        </>
                      )}
                      {p.note && <span className="text-muted-foreground"> · {p.note}</span>}
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="mb-1 font-medium">Email candidates (ranked)</p>
                <ul className="space-y-0.5">
                  {contact.email_candidates.length === 0 && (
                    <li className="text-muted-foreground">None.</li>
                  )}
                  {contact.email_candidates.map((cand, i) => (
                    <li key={i} className="font-mono">
                      {cand.email}
                      <span className="ml-1 font-sans text-muted-foreground">
                        {cand.provider} · {cand.verification_method}/{cand.verification_status} ·{" "}
                        {Math.round(cand.confidence * 100)}%
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

export function ContactsPanel({ companyId }: { companyId: string }) {
  const { token } = useAuth();
  const qc = useQueryClient();
  const [runId, setRunId] = useState<string | null>(null);

  const contacts = useQuery({
    queryKey: ["company", companyId, "contacts"],
    queryFn: () => companyContacts(token, companyId, { page_size: 100 }),
    enabled: Boolean(token && companyId),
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

  const discover = useMutation({
    mutationFn: () => contactsPipelineApi.discover(token, companyId),
    onSuccess: (data) => setRunId(data.run_id),
  });

  const rows = contacts.data?.data ?? [];
  const running = Boolean(runId) || discover.isPending;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-xs text-muted-foreground">
          Public data only. Guessed addresses are never used until verified.
        </p>
        <Button onClick={() => discover.mutate()} disabled={running}>
          {running ? "Discovering…" : "Discover contacts"}
        </Button>
      </div>

      {!contacts.isLoading && rows.length === 0 ? (
        <EmptyState>
          No contacts yet. Click <strong>Discover contacts</strong> to find engineering
          decision-makers.
        </EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Name</Th>
              <Th>Role</Th>
              <Th>Email</Th>
              <Th>Status</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <ContactRow key={c.id} contact={c} onChange={() => void contacts.refetch()} />
            ))}
          </tbody>
        </Table>
      )}
    </div>
  );
}
