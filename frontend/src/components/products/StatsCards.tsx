import type { ReactNode } from "react";
import type { TrendStats } from "@/api/queries/products";
import { PctChange } from "@/components/watches/TrendCell";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMoney, type Currency } from "@/lib/format";

function Stat({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Card className="p-4">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="tabular mt-1 text-lg font-semibold [&>span]:text-lg">{children}</dd>
    </Card>
  );
}

export function StatsCards({
  stats,
  loading = false,
  currency = "USD",
}: {
  stats: TrendStats | undefined;
  loading?: boolean;
  currency?: Currency;
}) {
  const labels = ["Low / High", "Average", "Change", "vs 30-day avg"];
  if (loading || !stats) {
    return (
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4" aria-busy={loading}>
        {labels.map((l) => (
          <Card key={l} className="p-4" data-testid="stat-skeleton">
            <Skeleton className="h-3 w-16" />
            <Skeleton className="mt-2 h-6 w-24" />
          </Card>
        ))}
      </div>
    );
  }
  return (
    <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
      <Stat label="Low / High">
        {formatMoney(stats.min, currency)} / {formatMoney(stats.max, currency)}
      </Stat>
      <Stat label="Average">{formatMoney(stats.mean, currency)}</Stat>
      <Stat label="Change">
        <PctChange pct={stats.pct_change ?? null} />
      </Stat>
      <Stat label="vs 30-day avg">
        <PctChange pct={stats.vs_30d_avg_pct ?? null} />
      </Stat>
    </dl>
  );
}
