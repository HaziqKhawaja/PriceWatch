import type { WatchSummary } from "@/api/queries/watches";
import { Sparkline } from "@/components/charts/Sparkline";
import { formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

export function PctChange({ pct }: { pct: number | null }) {
  if (pct === null) return <span className="tabular text-muted-foreground">—</span>;
  const zero = Number(Math.abs(pct).toFixed(1)) === 0;
  const glyph = zero ? "" : pct < 0 ? "▼ " : "▲ ";
  return (
    <span
      className={cn(
        "tabular text-xs font-medium",
        zero ? "text-muted-foreground" : pct < 0 ? "text-price-down" : "text-price-up",
      )}
    >
      <span aria-hidden="true">{glyph}</span>
      {formatPercent(pct)}
    </span>
  );
}

export function TrendCell({
  watch,
  width,
  className,
}: {
  watch: WatchSummary;
  width?: number;
  className?: string;
}) {
  return (
    <div className={cn("flex items-center gap-2", className)}>
      <Sparkline
        points={watch.trend.points}
        pctChange={watch.trend.pct_change}
        width={width}
      />
      <PctChange pct={watch.trend.pct_change} />
    </div>
  );
}
