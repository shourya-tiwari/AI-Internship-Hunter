/** Hand-rolled inline-SVG charts (no chart library — see docs/DECISIONS.md ADR-032). */

interface Point {
  label: string;
  value: number;
}

export function BarChart({ data, height = 120 }: { data: Point[]; height?: number }) {
  if (data.length === 0) {
    return <p className="text-sm text-muted-foreground">No data yet.</p>;
  }
  const max = Math.max(1, ...data.map((d) => d.value));
  const barW = 100 / data.length;
  return (
    <svg
      viewBox={`0 0 100 ${height}`}
      preserveAspectRatio="none"
      className="h-32 w-full"
      role="img"
      aria-label="bar chart"
    >
      {data.map((d, i) => {
        const h = (d.value / max) * (height - 4);
        return (
          <rect
            key={d.label + i}
            x={i * barW + barW * 0.15}
            y={height - h}
            width={barW * 0.7}
            height={h}
            className="fill-primary"
          >
            <title>{`${d.label}: ${d.value}`}</title>
          </rect>
        );
      })}
    </svg>
  );
}

export function LineChart({ data, height = 120 }: { data: Point[]; height?: number }) {
  if (data.length < 2) {
    return <p className="text-sm text-muted-foreground">Not enough data yet.</p>;
  }
  const max = Math.max(1, ...data.map((d) => d.value));
  const step = 100 / (data.length - 1);
  const pts = data.map((d, i) => `${i * step},${height - (d.value / max) * (height - 4)}`);
  return (
    <svg
      viewBox={`0 0 100 ${height}`}
      preserveAspectRatio="none"
      className="h-32 w-full"
      role="img"
      aria-label="line chart"
    >
      <polyline
        points={pts.join(" ")}
        fill="none"
        strokeWidth={1.5}
        className="stroke-primary"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

export function FunnelChart({ stages }: { stages: { stage: string; count: number }[] }) {
  const max = Math.max(1, ...stages.map((s) => s.count));
  return (
    <div className="space-y-1.5">
      {stages.map((s) => (
        <div key={s.stage} className="flex items-center gap-3 text-sm">
          <span className="w-40 shrink-0 text-muted-foreground">{prettyStage(s.stage)}</span>
          <div className="h-5 flex-1 overflow-hidden rounded bg-muted">
            <div
              className="flex h-full items-center justify-end bg-primary/80 px-2 text-xs font-medium text-primary-foreground"
              style={{ width: `${Math.max(4, (s.count / max) * 100)}%` }}
            >
              {s.count}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

function prettyStage(s: string): string {
  return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Turn a `{ "2026-09-01": 3, ... }` bucket map into ordered chart points. */
export function toSeries(buckets: Record<string, number>): Point[] {
  return Object.entries(buckets)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([label, value]) => ({ label, value }));
}
