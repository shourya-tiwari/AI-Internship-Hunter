"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { AiSpendWidget } from "@/components/ai-spend-widget";
import { AppShell } from "@/components/app-shell";
import { Card, CardTitle, CardValue } from "@/components/ui/card";
import { apiData } from "@/lib/api";
import { companiesApi, contactsApi, jobsApi } from "@/lib/api/resources";
import { useAuth } from "@/lib/auth";

interface Me {
  email: string | null;
  role: string;
  profile_complete: boolean;
}

export default function DashboardPage() {
  const { token } = useAuth();

  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => apiData<Me>("/api/v1/me", { token }),
    enabled: Boolean(token),
  });

  const companies = useCount("companies", () => companiesApi.list(token, { page_size: 1 }), token);
  const contacts = useCount("contacts", () => contactsApi.list(token, { page_size: 1 }), token);
  const jobs = useCount("jobs", () => jobsApi.list(token, { page_size: 1 }), token);
  const internships = useCount(
    "internships",
    () => jobsApi.list(token, { page_size: 1, is_internship: true }),
    token,
  );

  const cards = [
    { title: "Companies", value: companies, href: "/companies" },
    { title: "Contacts", value: contacts, href: "/contacts" },
    { title: "Jobs", value: jobs, href: "/jobs" },
    { title: "Internships", value: internships, href: "/jobs?is_internship=true" },
  ];

  return (
    <AppShell>
      <header className="mb-6">
        <h1 className="text-xl font-semibold">Dashboard</h1>
        <p className="text-sm text-muted-foreground">
          {me.data ? `Signed in as ${me.data.email ?? "owner"}` : "Loading…"}
        </p>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map((card) => (
          <Link key={card.title} href={card.href}>
            <Card className="transition-colors hover:border-primary">
              <CardTitle>{card.title}</CardTitle>
              <CardValue>{card.value ?? "…"}</CardValue>
            </Card>
          </Link>
        ))}
      </section>

      <section className="mt-6 grid gap-4 lg:grid-cols-2">
        <AiSpendWidget />
      </section>

      <p className="mt-8 text-sm text-muted-foreground">
        Automated contact discovery and outreach arrive in later milestones (see{" "}
        <code>docs/ROADMAP.md</code>). Discovery and AI research run now.
      </p>
    </AppShell>
  );
}

function useCount(
  key: string,
  fetcher: () => Promise<{ meta: { total: number } }>,
  token: string | null,
): number | null {
  const query = useQuery({
    queryKey: ["count", key],
    queryFn: fetcher,
    enabled: Boolean(token),
  });
  return query.data?.meta.total ?? null;
}
