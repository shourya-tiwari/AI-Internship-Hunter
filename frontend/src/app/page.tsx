"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { AiSpendWidget } from "@/components/ai-spend-widget";
import { AppShell } from "@/components/app-shell";
import { BarChart, FunnelChart, LineChart, toSeries } from "@/components/charts";
import { Card, CardTitle, CardValue } from "@/components/ui/card";
import { Badge } from "@/components/ui/misc";
import { analyticsApi, EXPORT_DATASETS } from "@/lib/api/analytics";
import { useAuth } from "@/lib/auth";

export default function DashboardPage() {
  const { token } = useAuth();
  const enabled = Boolean(token);

  const summary = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => analyticsApi.dashboard(token),
    enabled,
    refetchInterval: 60_000,
  });
  const funnel = useQuery({
    queryKey: ["dashboard-funnel"],
    queryFn: () => analyticsApi.funnel(token),
    enabled,
  });
  const activity = useQuery({
    queryKey: ["dashboard-activity"],
    queryFn: () => analyticsApi.activity(token, "day", 30),
    enabled,
  });

  const d = summary.data;

  return (
    <AppShell>
      <header className="mb-6 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">Operator dashboard</h1>
          <p className="text-sm text-muted-foreground">
            Live pipeline, delivery + response health.
          </p>
        </div>
        {d?.sending.global_paused && (
          <Badge className="bg-red-100 text-red-700">sending paused</Badge>
        )}
      </header>

      {!d && <p className="text-sm text-muted-foreground">Loading metrics…</p>}

      {d && (
        <>
          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Metric title="Companies discovered" value={d.companies.total} href="/companies" />
            <Metric title="Companies researched" value={d.companies.researched} href="/companies" />
            <Metric title="Contacts found" value={d.contacts.total} href="/contacts" />
            <Metric title="Verified emails" value={d.contacts.verified_emails} href="/contacts" />
            <Metric title="Outreach generated" value={d.outreach.generated} href="/outreach" />
            <Metric title="Awaiting approval" value={d.emails.awaiting_approval} href="/outreach" />
            <Metric title="Emails queued" value={d.emails.queued} href="/queue" />
            <Metric title="Emails sent" value={d.emails.sent} href="/queue" />
            <Metric title="Replies" value={d.replies.total} href="/conversations" />
            <Metric
              title="Positive reply rate"
              value={pct(d.rates.positive_reply_rate)}
              href="/conversations"
            />
            <Metric title="Bounce rate" value={pct(d.rates.bounce_rate)} href="/queue" />
            <Metric title="Interviews" value={d.interviews.total} href="/conversations" />
          </section>

          <section className="mt-6 grid gap-4 lg:grid-cols-2">
            <Card>
              <CardTitle>Response funnel</CardTitle>
              <div className="mt-3">
                {funnel.data ? (
                  <FunnelChart stages={funnel.data} />
                ) : (
                  <p className="text-sm text-muted-foreground">Loading…</p>
                )}
              </div>
            </Card>
            <Card>
              <CardTitle>Pipeline health · last 7 days</CardTitle>
              <ul className="mt-3 space-y-1 text-sm">
                {Object.entries(d.pipeline.runs_7d).map(([kind, n]) => (
                  <li key={kind} className="flex justify-between">
                    <span className="text-muted-foreground">{kind}</span>
                    <span className="tabular-nums">{n} run(s)</span>
                  </li>
                ))}
                <li className="flex justify-between border-t border-border pt-1">
                  <span className="text-muted-foreground">failed</span>
                  <span className="tabular-nums">{d.pipeline.failed_7d}</span>
                </li>
                {d.pipeline.last_run && (
                  <li className="flex justify-between">
                    <span className="text-muted-foreground">last run</span>
                    <span>
                      {d.pipeline.last_run.kind} · {d.pipeline.last_run.status}
                    </span>
                  </li>
                )}
              </ul>
            </Card>
          </section>

          <section className="mt-6 grid gap-4 lg:grid-cols-2">
            <Card>
              <CardTitle>Companies + contacts discovered · 30 days</CardTitle>
              <div className="mt-3">
                {activity.data ? (
                  <BarChart data={toSeries(activity.data.companies)} />
                ) : (
                  <p className="text-sm text-muted-foreground">Loading…</p>
                )}
              </div>
            </Card>
            <Card>
              <CardTitle>Emails sent + replies · 30 days</CardTitle>
              <div className="mt-3">
                {activity.data ? (
                  <LineChart data={toSeries(activity.data.emails_sent)} />
                ) : (
                  <p className="text-sm text-muted-foreground">Loading…</p>
                )}
              </div>
            </Card>
          </section>

          <section className="mt-6 grid gap-4 lg:grid-cols-3">
            <Card>
              <CardTitle>Gmail sending</CardTitle>
              <dl className="mt-2 space-y-1 text-sm">
                <Row
                  label="Sent today"
                  value={`${d.sending.sent_today} / ${d.sending.daily_cap}`}
                />
                <Row
                  label="Sent this hour"
                  value={`${d.sending.sent_this_hour} / ${d.sending.hourly_cap}`}
                />
                <Row label="In send window" value={d.sending.within_window ? "yes" : "no"} />
                <Row
                  label="Next send"
                  value={
                    d.sending.next_send_at ? new Date(d.sending.next_send_at).toLocaleString() : "—"
                  }
                />
              </dl>
            </Card>
            <Card>
              <CardTitle>Queue</CardTitle>
              <dl className="mt-2 space-y-1 text-sm">
                <Row label="Queued" value={d.emails.queued} />
                <Row label="Sending" value={d.emails.sending} />
                <Row label="Failed" value={d.emails.failed} />
                <Row label="Replied" value={d.emails.replied} />
                <Row label="Bounced" value={d.emails.bounced} />
              </dl>
            </Card>
            <Card>
              <CardTitle>Notifications</CardTitle>
              <dl className="mt-2 space-y-1 text-sm">
                {Object.entries(d.notifications).length === 0 && (
                  <p className="text-muted-foreground">None yet.</p>
                )}
                {Object.entries(d.notifications).map(([status, n]) => (
                  <Row key={status} label={status} value={n} />
                ))}
              </dl>
              <Link
                href="/notifications"
                className="mt-3 inline-block text-sm text-primary hover:underline"
              >
                View all →
              </Link>
            </Card>
          </section>

          <section className="mt-6 grid gap-4 lg:grid-cols-2">
            <DailyReportCard />
            <AiSpendWidget />
            <Card>
              <CardTitle>CSV export</CardTitle>
              <div className="mt-3 flex flex-wrap gap-2">
                {EXPORT_DATASETS.map((ds) => (
                  <a
                    key={ds}
                    href={analyticsApi.exportUrl(ds)}
                    className="rounded-md border border-border px-2.5 py-1 text-xs hover:border-primary"
                  >
                    {ds}
                  </a>
                ))}
              </div>
              <Link
                href="/activity"
                className="mt-4 inline-block text-sm text-primary hover:underline"
              >
                Searchable activity timeline →
              </Link>
            </Card>
          </section>
        </>
      )}
    </AppShell>
  );
}

function DailyReportCard() {
  const { token } = useAuth();
  const report = useQuery({
    queryKey: ["report", "daily"],
    queryFn: () => analyticsApi.report(token, "daily"),
    enabled: Boolean(token),
    retry: false,
  });
  return (
    <Card>
      <CardTitle>Latest daily report</CardTitle>
      {report.data ? (
        <>
          <p className="mt-2 text-xs text-muted-foreground">{report.data.period_key}</p>
          <pre className="mt-2 max-h-40 overflow-y-auto whitespace-pre-wrap text-xs text-muted-foreground">
            {report.data.rendered_md.split("\n").slice(0, 12).join("\n")}
          </pre>
          <Link href="/reports" className="mt-2 inline-block text-sm text-primary hover:underline">
            Open reports →
          </Link>
        </>
      ) : (
        <p className="mt-2 text-sm text-muted-foreground">
          No report generated yet — runs after <code>daily-report:run</code>.
        </p>
      )}
    </Card>
  );
}

function Metric({ title, value, href }: { title: string; value: number | string; href: string }) {
  return (
    <Link href={href}>
      <Card className="transition-colors hover:border-primary">
        <CardTitle>{title}</CardTitle>
        <CardValue>{value}</CardValue>
      </Card>
    </Link>
  );
}

function Row({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="flex justify-between">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="tabular-nums">{value}</dd>
    </div>
  );
}

function pct(v: number): string {
  return `${Math.round(v * 1000) / 10}%`;
}
