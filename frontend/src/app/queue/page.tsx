"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import {
  emailQueueApi,
  gmailApi,
  type EmailQueueRow,
  type QueueStatus,
} from "@/lib/api/email-queue";
import { useAuth } from "@/lib/auth";

const STATUS_CLASS: Record<string, string> = {
  scheduled: "border-blue-500/40 bg-blue-500/10 text-blue-600 dark:text-blue-400",
  sending: "border-blue-500/40 bg-blue-500/10 text-blue-600 dark:text-blue-400",
  sent: "border-green-500/40 bg-green-500/10 text-green-600 dark:text-green-400",
  waiting_cooldown: "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400",
  failed: "border-red-500/40 bg-red-500/10 text-red-600 dark:text-red-400",
  cancelled: "text-muted-foreground",
};

function GmailCard() {
  const { token } = useAuth();
  const qc = useQueryClient();
  const conn = useQuery({
    queryKey: ["gmail-status"],
    queryFn: () => gmailApi.status(token),
    enabled: Boolean(token),
  });
  const connect = useMutation({
    mutationFn: async () => {
      const { authorization_url } = await gmailApi.oauthUrl(token);
      window.location.href = authorization_url;
    },
  });
  const disconnect = useMutation({
    mutationFn: () => gmailApi.disconnect(token),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["gmail-status"] }),
  });

  const c = conn.data;
  return (
    <Card>
      <CardTitle>Gmail</CardTitle>
      {c?.connected ? (
        <div className="mt-2 space-y-1 text-sm">
          <p>
            Connected as <span className="font-mono">{c.email_address}</span>
          </p>
          {!c.sending_domain_ok && (
            <p className="text-amber-600 dark:text-amber-400">
              This account is not on the configured sending domain.
            </p>
          )}
          <Button
            variant="outline"
            onClick={() => disconnect.mutate()}
            disabled={disconnect.isPending}
          >
            Disconnect
          </Button>
        </div>
      ) : (
        <div className="mt-2 space-y-2 text-sm">
          <p className="text-muted-foreground">
            Not connected. Nothing can be sent until you connect the sending account.
          </p>
          <Button onClick={() => connect.mutate()} disabled={connect.isPending}>
            Connect Gmail
          </Button>
        </div>
      )}
    </Card>
  );
}

function StatusPanel() {
  const { token } = useAuth();
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: ["queue-status"],
    queryFn: () => emailQueueApi.status(token),
    enabled: Boolean(token),
    refetchInterval: 15000,
  });
  const pause = useMutation({
    mutationFn: () => emailQueueApi.pause(token),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["queue-status"] }),
  });
  const resume = useMutation({
    mutationFn: () => emailQueueApi.resume(token),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["queue-status"] }),
  });

  const s = status.data;
  return (
    <Card>
      <div className="flex items-center justify-between">
        <CardTitle>Sending status</CardTitle>
        {s?.global_paused ? (
          <Button onClick={() => resume.mutate()} disabled={resume.isPending}>
            Resume sending
          </Button>
        ) : (
          <Button
            variant="outline"
            className="text-red-500"
            onClick={() => pause.mutate()}
            disabled={pause.isPending}
          >
            Emergency stop
          </Button>
        )}
      </div>
      {s && (
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
          <dt className="text-muted-foreground">Global pause</dt>
          <dd>{s.global_paused ? "ON" : "off"}</dd>
          <dt className="text-muted-foreground">Sent today</dt>
          <dd>
            {s.sent_today} / {s.effective_daily_cap}
            {s.effective_daily_cap !== s.daily_cap && ` (warmup; cap ${s.daily_cap})`}
          </dd>
          <dt className="text-muted-foreground">Sent this hour</dt>
          <dd>
            {s.sent_this_hour} / {s.hourly_cap}
          </dd>
          <dt className="text-muted-foreground">Window</dt>
          <dd>
            {s.window.start}–{s.window.end} {s.window.timezone}{" "}
            {s.within_window ? "(open)" : "(closed)"}
          </dd>
          <dt className="text-muted-foreground">Next send</dt>
          <dd>{s.next_send_at ? new Date(s.next_send_at).toLocaleString() : "—"}</dd>
        </dl>
      )}
    </Card>
  );
}

function QueueRow({ row, onChange }: { row: EmailQueueRow; onChange: () => void }) {
  const { token } = useAuth();
  const [open, setOpen] = useState(false);
  const detail = useQuery({
    queryKey: ["queue-row", row.id],
    queryFn: () => emailQueueApi.get(token, row.id),
    enabled: Boolean(token && open),
  });
  const sendNow = useMutation({
    mutationFn: () => emailQueueApi.sendNow(token, row.id),
    onSuccess: onChange,
  });
  const retry = useMutation({
    mutationFn: () => emailQueueApi.retry(token, row.id),
    onSuccess: onChange,
  });
  const cancel = useMutation({
    mutationFn: () => emailQueueApi.cancel(token, row.id),
    onSuccess: onChange,
  });

  const canSend = ["scheduled", "waiting_cooldown", "failed"].includes(row.status);
  const canCancel = !["sent", "cancelled", "closed", "replied"].includes(row.status);

  return (
    <>
      <tr>
        <Td className="font-mono text-xs">{row.to_email}</Td>
        <Td>
          <Badge className={STATUS_CLASS[row.status] ?? ""}>{row.status}</Badge>
          {row.force_send && <Badge className="ml-1">send-now</Badge>}
        </Td>
        <Td className="text-muted-foreground">
          {row.status === "sent"
            ? row.sent_at && new Date(row.sent_at).toLocaleString()
            : row.scheduled_for && new Date(row.scheduled_for).toLocaleString()}
        </Td>
        <Td className="text-muted-foreground">
          {row.attempts}/{row.max_attempts}
          {row.last_error && (
            <span className="ml-1 text-red-500">· {row.last_error.slice(0, 60)}</span>
          )}
        </Td>
        <Td className="whitespace-nowrap text-right text-xs">
          <button
            className="text-muted-foreground hover:text-foreground"
            onClick={() => setOpen((v) => !v)}
          >
            {open ? "Hide" : "Trail"}
          </button>
          {canSend && (
            <button
              className="ml-3 text-muted-foreground hover:text-foreground"
              onClick={() => (row.status === "failed" ? retry : sendNow).mutate()}
            >
              {row.status === "failed" ? "Retry" : "Send now"}
            </button>
          )}
          {canCancel && (
            <button className="ml-3 text-red-500 hover:underline" onClick={() => cancel.mutate()}>
              Cancel
            </button>
          )}
        </Td>
      </tr>
      {open && (
        <tr>
          <td colSpan={5} className="border-b border-border bg-muted/30 px-3 py-2 text-xs">
            {detail.data?.message && (
              <p className="mb-2">
                <span className="font-medium">{detail.data.message.subject}</span> —{" "}
                {detail.data.message.body.slice(0, 200)}…
              </p>
            )}
            <ol className="space-y-0.5">
              {(detail.data?.events ?? []).map((e) => (
                <li key={e.id}>
                  <span className="text-muted-foreground">
                    {new Date(e.occurred_at).toLocaleString()}
                  </span>{" "}
                  <span className="font-medium">{e.type}</span>
                  {Object.keys(e.payload).length > 0 && (
                    <span className="text-muted-foreground"> {JSON.stringify(e.payload)}</span>
                  )}
                </li>
              ))}
            </ol>
          </td>
        </tr>
      )}
    </>
  );
}

const TABS: { key: QueueStatus | "active" | "all"; label: string }[] = [
  { key: "active", label: "Active" },
  { key: "failed", label: "Failed" },
  { key: "sent", label: "Sent" },
  { key: "cancelled", label: "Cancelled" },
  { key: "all", label: "All" },
];

function BulkEnqueueCard({ onDone }: { onDone: () => void }) {
  const { token } = useAuth();
  const [preview, setPreview] = useState<Awaited<
    ReturnType<typeof emailQueueApi.bulkEnqueue>
  > | null>(null);

  const dry = useMutation({
    mutationFn: () => emailQueueApi.bulkEnqueue(token, true),
    onSuccess: setPreview,
  });
  const run = useMutation({
    mutationFn: () => emailQueueApi.bulkEnqueue(token, false),
    onSuccess: () => {
      setPreview(null);
      onDone();
    },
  });

  return (
    <Card>
      <div className="flex items-center justify-between">
        <CardTitle>Bulk Automation</CardTitle>
        <Button variant="outline" onClick={() => dry.mutate()} disabled={dry.isPending}>
          Preview schedule
        </Button>
      </div>
      {preview ? (
        <div className="mt-2 space-y-2 text-sm">
          <p className="text-muted-foreground">
            {preview.selected} approved draft(s): {preview.scheduled} scheduled, {preview.deferred}{" "}
            waiting (company cooldown / serialization).
          </p>
          <ul className="max-h-40 space-y-0.5 overflow-y-auto text-xs">
            {preview.preview.map((p) => (
              <li key={p.outreach_message_id}>
                {new Date(p.scheduled_for).toLocaleString()} — {p.status}
                {p.cooldown_reason ? ` (${p.cooldown_reason})` : ""}
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <Button onClick={() => run.mutate()} disabled={run.isPending}>
              {run.isPending ? "Enqueuing…" : "Enqueue all"}
            </Button>
            <Button variant="outline" onClick={() => setPreview(null)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <p className="mt-2 text-sm text-muted-foreground">
          Enqueue every <strong>approved</strong> email draft with a spread schedule (random gaps,
          caps, one active send per company). Per-company / per-priority mode overrides live in
          <code> settings → sending.mode_overrides</code>.
        </p>
      )}
    </Card>
  );
}

export default function QueuePage() {
  const { token } = useAuth();
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("active");

  const rows = useQuery({
    queryKey: ["email-queue", tab],
    queryFn: () =>
      emailQueueApi.list(token, {
        page_size: 100,
        ...(tab === "all" || tab === "active" ? {} : { status: tab }),
      }),
    enabled: Boolean(token),
    refetchInterval: 15000,
  });

  const visible = (rows.data ?? []).filter((r) =>
    tab === "active"
      ? ["scheduled", "sending", "waiting_cooldown", "waiting_approval"].includes(r.status)
      : true,
  );

  return (
    <AppShell>
      <h1 className="mb-4 text-xl font-semibold">Send queue</h1>
      <div className="mb-6 grid gap-4 md:grid-cols-2">
        <StatusPanel />
        <GmailCard />
        <BulkEnqueueCard onDone={() => void rows.refetch()} />
      </div>

      <nav className="mb-3 flex gap-4 border-b border-border text-sm">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`-mb-px border-b-2 pb-2 ${
              tab === t.key
                ? "border-primary font-medium"
                : "border-transparent text-muted-foreground"
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {!rows.isLoading && visible.length === 0 ? (
        <EmptyState>
          Nothing here. Approve a draft on a company&apos;s Outreach tab to queue it.
        </EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Recipient</Th>
              <Th>Status</Th>
              <Th>When</Th>
              <Th>Attempts</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {visible.map((r) => (
              <QueueRow key={r.id} row={r} onChange={() => void rows.refetch()} />
            ))}
          </tbody>
        </Table>
      )}
    </AppShell>
  );
}
