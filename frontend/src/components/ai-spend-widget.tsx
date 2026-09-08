"use client";

import { useQuery } from "@tanstack/react-query";

import { Card, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/misc";
import { researchApi } from "@/lib/api/research";
import { useAuth } from "@/lib/auth";

export function AiSpendWidget() {
  const { token } = useAuth();
  const spend = useQuery({
    queryKey: ["ai-spend"],
    queryFn: () => researchApi.aiSpend(token),
    enabled: Boolean(token),
  });

  const d = spend.data;
  if (!d) return null;

  const pct = d.budget_usd > 0 ? Math.min(100, (d.spent_usd / d.budget_usd) * 100) : 0;

  return (
    <Card>
      <div className="flex items-center justify-between">
        <CardTitle>AI spend · {d.month}</CardTitle>
        {d.exceeded && <Badge className="bg-red-100 text-red-700">budget reached</Badge>}
      </div>
      <p className="mt-2 text-2xl font-semibold tabular-nums">
        ${d.spent_usd.toFixed(2)}
        <span className="text-sm font-normal text-muted-foreground">
          {" "}
          / ${d.budget_usd.toFixed(2)}
        </span>
      </p>
      <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-muted">
        <div
          className={pct >= 100 ? "h-full bg-red-500" : "h-full bg-primary"}
          style={{ width: `${pct}%` }}
        />
      </div>
      <ul className="mt-3 space-y-1 text-sm text-muted-foreground">
        {d.by_purpose.map((row) => (
          <li key={row.purpose} className="flex justify-between">
            <span>{row.purpose}</span>
            <span className="tabular-nums">
              ${row.cost_usd.toFixed(4)} · {row.calls} call{row.calls === 1 ? "" : "s"}
            </span>
          </li>
        ))}
        {d.by_purpose.length === 0 && <li>No AI calls yet this month.</li>}
      </ul>
    </Card>
  );
}
