"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import { Select } from "@/components/ui/select";
import {
  NOTIFICATION_CHANNELS,
  NOTIFICATION_STATUSES,
  notificationsApi,
  type NotificationChannel,
} from "@/lib/api/notifications";
import { useAuth } from "@/lib/auth";

const STATUS_CLASS: Record<string, string> = {
  sent: "border-green-500/40 bg-green-500/10 text-green-600 dark:text-green-400",
  pending: "border-blue-500/40 bg-blue-500/10 text-blue-600 dark:text-blue-400",
  retrying: "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400",
  failed: "border-red-500/40 bg-red-500/10 text-red-600 dark:text-red-400",
  skipped: "text-muted-foreground",
};

export default function NotificationsPage() {
  const { token } = useAuth();
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [channel, setChannel] = useState("");

  const list = useQuery({
    queryKey: ["notifications", status, channel],
    queryFn: () => notificationsApi.list(token, { status, channel }),
    enabled: Boolean(token),
    refetchInterval: 30_000,
  });

  const retry = useMutation({
    mutationFn: (id: string) => notificationsApi.retry(token, id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const resend = useMutation({
    mutationFn: (id: string) => notificationsApi.resend(token, id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });

  return (
    <AppShell>
      <header className="mb-6">
        <h1 className="text-xl font-semibold">Notifications</h1>
        <p className="text-sm text-muted-foreground">
          Delivery history for routed pipeline events. n8n only watches workflow health — product
          alerts live here.
        </p>
      </header>

      <TestCard />

      <div className="mt-6 mb-3 flex gap-3">
        <Select
          className="w-48"
          value={status}
          placeholder="All statuses"
          options={NOTIFICATION_STATUSES}
          onChange={(e) => setStatus(e.target.value)}
        />
        <Select
          className="w-48"
          value={channel}
          placeholder="All channels"
          options={NOTIFICATION_CHANNELS}
          onChange={(e) => setChannel(e.target.value)}
        />
      </div>

      {list.data && list.data.length === 0 && <EmptyState>No notifications yet.</EmptyState>}

      {list.data && list.data.length > 0 && (
        <Table>
          <thead>
            <tr>
              <Th>When</Th>
              <Th>Event</Th>
              <Th>Channel</Th>
              <Th>Status</Th>
              <Th>Attempts</Th>
              <Th>Title</Th>
              <Th> </Th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((n) => (
              <tr key={n.id}>
                <Td className="whitespace-nowrap text-muted-foreground">
                  {new Date(n.created_at).toLocaleString()}
                </Td>
                <Td className="font-mono text-xs">{n.event_type}</Td>
                <Td>{n.channel}</Td>
                <Td>
                  <Badge className={STATUS_CLASS[n.status]}>{n.status}</Badge>
                </Td>
                <Td className="tabular-nums">
                  {n.attempts}/{n.max_attempts}
                </Td>
                <Td>
                  <span title={n.last_error ?? undefined}>{n.title}</span>
                </Td>
                <Td className="whitespace-nowrap">
                  {(n.status === "failed" || n.status === "skipped") && (
                    <Button
                      variant="outline"
                      className="mr-2 h-7 px-2 text-xs"
                      onClick={() => retry.mutate(n.id)}
                    >
                      Retry
                    </Button>
                  )}
                  <Button
                    variant="outline"
                    className="h-7 px-2 text-xs"
                    onClick={() => resend.mutate(n.id)}
                  >
                    Resend
                  </Button>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </AppShell>
  );
}

function TestCard() {
  const { token } = useAuth();
  const [channel, setChannel] = useState<NotificationChannel>("telegram");
  const test = useMutation({
    mutationFn: () => notificationsApi.test(token, channel),
  });

  return (
    <Card>
      <CardTitle>Send a test notification</CardTitle>
      <div className="mt-3 flex items-center gap-3">
        <Select
          className="w-48"
          value={channel}
          options={NOTIFICATION_CHANNELS}
          onChange={(e) => setChannel(e.target.value as NotificationChannel)}
        />
        <Button onClick={() => test.mutate()} disabled={test.isPending}>
          {test.isPending ? "Sending…" : "Send test"}
        </Button>
        {test.data && (
          <span className={test.data.delivered ? "text-green-600" : "text-red-600"}>
            {test.data.delivered ? "delivered" : `failed: ${test.data.error ?? "unknown"}`}
          </span>
        )}
      </div>
    </Card>
  );
}
