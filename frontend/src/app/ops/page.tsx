"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardTitle, CardValue } from "@/components/ui/card";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import { opsApi } from "@/lib/api/ops";
import { useAuth } from "@/lib/auth";

export default function OpsPage() {
  const { token } = useAuth();
  const qc = useQueryClient();

  const diag = useQuery({
    queryKey: ["diagnostics"],
    queryFn: () => opsApi.diagnostics(token),
    enabled: Boolean(token),
    refetchInterval: 30_000,
  });
  const dlq = useQuery({
    queryKey: ["dead-letters"],
    queryFn: () => opsApi.deadLetters(token),
    enabled: Boolean(token),
    refetchInterval: 30_000,
  });

  const requeue = useMutation({
    mutationFn: (id: string) => opsApi.requeue(token, id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["dead-letters"] }),
  });
  const discard = useMutation({
    mutationFn: (id: string) => opsApi.discard(token, id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["dead-letters"] }),
  });

  const d = diag.data;

  return (
    <AppShell>
      <header className="mb-6">
        <h1 className="text-xl font-semibold">Operations</h1>
        <p className="text-sm text-muted-foreground">
          Diagnostics snapshot, circuit-breaker state, and the dead-letter queue. Prometheus
          metrics: <code>/api/v1/metrics</code>.
        </p>
      </header>

      {d && (
        <>
          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Metric title="Queue total" value={d.queue_total} />
            <Metric title="Sent / 1h" value={d.emails_sent_1h} />
            <Metric title="Pipeline failures / 24h" value={d.pipeline_failures_24h} />
            <Metric title="Dead letters" value={d.dead_letter_pending} />
            <Metric title="Notifications failed / 24h" value={d.notifications_failed_24h} />
            <Metric title="Notifications pending" value={d.notifications_pending} />
            <Metric title="AI spend MTD" value={`$${d.ai_spend_usd_mtd.toFixed(2)}`} />
            <Metric title="Version" value={d.version} />
          </section>

          <Card className="mt-6">
            <CardTitle>Circuit breakers</CardTitle>
            {d.circuit_breakers.length === 0 && (
              <p className="mt-2 text-sm text-muted-foreground">
                No breaker has tripped since the last worker restart.
              </p>
            )}
            <ul className="mt-2 space-y-1 text-sm">
              {d.circuit_breakers.map((b) => (
                <li key={b.name} className="flex items-center justify-between">
                  <span className="font-mono text-xs">{b.name}</span>
                  <span className="flex items-center gap-2">
                    <Badge
                      className={
                        b.state === "closed"
                          ? "border-green-500/40 bg-green-500/10 text-green-600"
                          : "border-red-500/40 bg-red-500/10 text-red-600"
                      }
                    >
                      {b.state}
                    </Badge>
                    <span className="text-muted-foreground">{b.trips} trip(s)</span>
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        </>
      )}

      <section className="mt-6">
        <h2 className="mb-2 text-sm font-semibold">Dead-letter queue</h2>
        {dlq.data && dlq.data.length === 0 && (
          <EmptyState>Nothing dead-lettered. Exhausted Celery tasks land here.</EmptyState>
        )}
        {dlq.data && dlq.data.length > 0 && (
          <Table>
            <thead>
              <tr>
                <Th>When</Th>
                <Th>Task</Th>
                <Th>Args</Th>
                <Th>Error</Th>
                <Th>Retries</Th>
                <Th> </Th>
              </tr>
            </thead>
            <tbody>
              {dlq.data.map((row) => (
                <tr key={row.id}>
                  <Td className="whitespace-nowrap text-muted-foreground">
                    {new Date(row.created_at).toLocaleString()}
                  </Td>
                  <Td className="font-mono text-xs">{row.task_name}</Td>
                  <Td className="max-w-xs truncate font-mono text-xs">
                    {JSON.stringify(row.task_args)}
                  </Td>
                  <Td className="max-w-sm truncate" title={row.error}>
                    {row.error}
                  </Td>
                  <Td className="tabular-nums">{row.retries}</Td>
                  <Td className="whitespace-nowrap">
                    <Button
                      variant="outline"
                      className="mr-2 h-7 px-2 text-xs"
                      onClick={() => requeue.mutate(row.id)}
                    >
                      Requeue
                    </Button>
                    <Button
                      variant="outline"
                      className="h-7 px-2 text-xs"
                      onClick={() => discard.mutate(row.id)}
                    >
                      Discard
                    </Button>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </section>
    </AppShell>
  );
}

function Metric({ title, value }: { title: string; value: number | string }) {
  return (
    <Card>
      <CardTitle>{title}</CardTitle>
      <CardValue>{value}</CardValue>
    </Card>
  );
}
