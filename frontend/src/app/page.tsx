"use client";

import { useQuery } from "@tanstack/react-query";

import { AppShell } from "@/components/app-shell";
import { Card, CardTitle, CardValue } from "@/components/ui/card";
import { apiData } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface Me {
  email: string | null;
  role: string;
  profile_complete: boolean;
}

// M0: the dashboard is a placeholder. Real aggregates arrive in M10 (ROADMAP.md).
const PLACEHOLDER_CARDS = [
  { title: "Companies", hint: "Discovery starts in M2" },
  { title: "Contacts", hint: "Contact discovery in M4" },
  { title: "Emails sent", hint: "Sending in M6" },
  { title: "Replies", hint: "Reply tracking in M8" },
];

export default function DashboardPage() {
  const { token } = useAuth();
  const { data: me } = useQuery({
    queryKey: ["me"],
    queryFn: () => apiData<Me>("/api/v1/me", { token }),
    enabled: Boolean(token),
  });

  return (
    <AppShell>
      <header className="mb-6">
        <h1 className="text-xl font-semibold">Dashboard</h1>
        <p className="text-sm text-muted-foreground">
          {me ? `Signed in as ${me.email ?? "owner"}` : "Loading…"}
          {me && !me.profile_complete && " — complete your profile in Settings to enable outreach"}
        </p>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {PLACEHOLDER_CARDS.map((card) => (
          <Card key={card.title}>
            <CardTitle>{card.title}</CardTitle>
            <CardValue>—</CardValue>
            <p className="mt-1 text-xs text-muted-foreground">{card.hint}</p>
          </Card>
        ))}
      </section>

      <p className="mt-8 text-sm text-muted-foreground">
        The walking skeleton is live. Follow <code>docs/ROADMAP.md</code> for what lands next.
      </p>
    </AppShell>
  );
}
