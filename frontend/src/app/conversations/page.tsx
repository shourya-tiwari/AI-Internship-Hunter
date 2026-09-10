"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import { outreachAnalyticsApi, threadsApi, type Thread } from "@/lib/api/threads";
import { useAuth } from "@/lib/auth";

const STATUS_CLASS: Record<string, string> = {
  awaiting_reply: "border-blue-500/40 bg-blue-500/10 text-blue-600 dark:text-blue-400",
  replied: "border-green-500/40 bg-green-500/10 text-green-600 dark:text-green-400",
  closed: "text-muted-foreground",
};

function AnalyticsCard() {
  const { token } = useAuth();
  const a = useQuery({
    queryKey: ["outreach-analytics"],
    queryFn: () => outreachAnalyticsApi.get(token, 30),
    enabled: Boolean(token),
  });
  const d = a.data;
  return (
    <Card>
      <CardTitle>Last 30 days</CardTitle>
      {d && (
        <dl className="mt-2 grid grid-cols-3 gap-x-4 gap-y-1 text-sm">
          <Stat label="Sent" value={d.sent} />
          <Stat label="Delivered" value={d.delivered} />
          <Stat label="Bounced" value={d.bounced} />
          <Stat label="Replies" value={d.threads_replied} />
          <Stat label="Follow-ups" value={d.followups_sent} />
          <Stat label="Reply rate" value={`${Math.round(d.reply_rate * 100)}%`} />
        </dl>
      )}
    </Card>
  );
}

function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <>
      <dt className="col-span-2 text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium">{value}</dd>
    </>
  );
}

function ThreadDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { token } = useAuth();
  const qc = useQueryClient();
  const detail = useQuery({
    queryKey: ["thread", id],
    queryFn: () => threadsApi.get(token, id),
    enabled: Boolean(token),
  });
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["threads"] });
    void detail.refetch();
  };
  const resume = useMutation({
    mutationFn: () => threadsApi.resumeQueue(token, id),
    onSuccess: invalidate,
  });
  const cancel = useMutation({
    mutationFn: () => threadsApi.cancelQueue(token, id),
    onSuccess: invalidate,
  });
  const draft = useMutation({ mutationFn: () => threadsApi.draftReply(token, id) });

  const t = detail.data;
  return (
    <div className="fixed inset-y-0 right-0 z-40 w-full max-w-xl overflow-y-auto border-l border-border bg-background p-5 shadow-xl">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-lg font-semibold">{t?.subject ?? "Conversation"}</h2>
        <button className="text-sm text-muted-foreground hover:text-foreground" onClick={onClose}>
          Close
        </button>
      </div>
      {t && (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
            <Badge className={STATUS_CLASS[t.status] ?? ""}>{t.status}</Badge>
            <Badge>{t.sentiment}</Badge>
            <span className="text-muted-foreground">
              follow-ups {t.followups_sent}/{t.max_followups}
              {t.next_followup_at && ` · next ${new Date(t.next_followup_at).toLocaleDateString()}`}
            </span>
          </div>
          <div className="mb-4 flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => resume.mutate()} disabled={resume.isPending}>
              Resume queue
            </Button>
            <Button
              variant="outline"
              className="text-red-500"
              onClick={() => cancel.mutate()}
              disabled={cancel.isPending}
            >
              Cancel queue
            </Button>
            <Button variant="outline" onClick={() => draft.mutate()} disabled={draft.isPending}>
              {draft.isPending ? "Drafting…" : "Draft a reply"}
            </Button>
          </div>
          {draft.data && (
            <Card className="mb-4">
              <CardTitle>Suggested reply (draft)</CardTitle>
              <p className="mt-2 whitespace-pre-wrap text-sm">{draft.data.body}</p>
              <p className="mt-2 text-xs text-muted-foreground">
                Review + send from the contact&apos;s Outreach tab.
              </p>
            </Card>
          )}
          <ol className="space-y-3">
            {t.timeline.map((e, i) => (
              <li
                key={i}
                className={`rounded border border-border p-3 text-sm ${
                  e.kind === "inbound" ? "bg-muted/40" : ""
                }`}
              >
                <div className="mb-1 flex items-center gap-2 text-xs text-muted-foreground">
                  <span className="font-medium text-foreground">
                    {e.kind === "inbound" ? "Reply" : e.type.replace(/_/g, " ")}
                  </span>
                  {e.intent && <Badge>{e.intent}</Badge>}
                  {e.is_auto_reply && <Badge>auto</Badge>}
                  {e.status && <span>{e.status}</span>}
                  <span>{new Date(e.at).toLocaleString()}</span>
                </div>
                <p className="whitespace-pre-wrap">{(e.body ?? "").slice(0, 800)}</p>
              </li>
            ))}
          </ol>
        </>
      )}
    </div>
  );
}

export default function ConversationsPage() {
  const { token } = useAuth();
  const [tab, setTab] = useState<"awaiting_reply" | "replied" | "closed" | "all">("awaiting_reply");
  const [open, setOpen] = useState<string | null>(null);

  const threads = useQuery({
    queryKey: ["threads", tab],
    queryFn: () =>
      threadsApi.list(token, { page_size: 100, ...(tab === "all" ? {} : { status: tab }) }),
    enabled: Boolean(token),
    refetchInterval: 20000,
  });

  const rows: Thread[] = threads.data ?? [];

  return (
    <AppShell>
      <div className="mb-4 grid gap-4 md:grid-cols-[1fr_320px]">
        <div>
          <h1 className="text-xl font-semibold">Conversations</h1>
          <p className="text-sm text-muted-foreground">
            Replies pause a company&apos;s queue automatically. Resume or cancel from a thread.
          </p>
        </div>
        <AnalyticsCard />
      </div>

      <nav className="mb-3 flex gap-4 border-b border-border text-sm">
        {(["awaiting_reply", "replied", "closed", "all"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`-mb-px border-b-2 pb-2 capitalize ${
              tab === t ? "border-primary font-medium" : "border-transparent text-muted-foreground"
            }`}
          >
            {t.replace(/_/g, " ")}
          </button>
        ))}
      </nav>

      {!threads.isLoading && rows.length === 0 ? (
        <EmptyState>No conversations here yet.</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Subject</Th>
              <Th>Status</Th>
              <Th>Sentiment</Th>
              <Th>Follow-ups</Th>
              <Th>Last activity</Th>
            </tr>
          </thead>
          <tbody>
            {rows.map((t) => (
              <tr
                key={t.id}
                className="cursor-pointer hover:bg-muted/40"
                onClick={() => setOpen(t.id)}
              >
                <Td className="font-medium">{t.subject ?? t.gmail_thread_id}</Td>
                <Td>
                  <Badge className={STATUS_CLASS[t.status] ?? ""}>{t.status}</Badge>
                </Td>
                <Td className="text-muted-foreground">{t.sentiment}</Td>
                <Td className="text-muted-foreground">
                  {t.followups_sent}/{t.max_followups}
                </Td>
                <Td className="text-muted-foreground">
                  {new Date(
                    t.last_inbound_at ?? t.last_outbound_at ?? t.updated_at,
                  ).toLocaleString()}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}

      {open && <ThreadDrawer id={open} onClose={() => setOpen(null)} />}
    </AppShell>
  );
}
