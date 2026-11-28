import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { TrendPoint } from "@/api/queries/products";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMoney, type Currency } from "@/lib/format";
import type { RangeKey } from "@/lib/ranges";
import { useElementWidth } from "@/lib/useElementWidth";
import { cn } from "@/lib/utils";
import {
  computeYDomain,
  computeYTicks,
  isTargetInView,
  formatTooltipDate,
  formatXTick,
  formatYTick,
  summarizeSeries,
} from "./chartFormat";

export interface PriceChartProps {
  series: TrendPoint[];
  targetPrice: number | null;
  rangeKey: RangeKey;
  currency?: Currency;
  height?: number;
  className?: string;
}

export function ChartTooltipContent({
  point,
  currency = "USD",
}: {
  point: Pick<TrendPoint, "date" | "price" | "in_stock"> | null | undefined;
  currency?: Currency;
}) {
  if (!point) return null;
  return (
    <div className="rounded-lg border bg-card px-3 py-2 text-card-foreground shadow-md">
      <p className="text-xs text-muted-foreground">{formatTooltipDate(point.date)}</p>
      <p className="tabular text-sm font-semibold">
        {formatMoney(point.price, currency)}
      </p>
      {point.in_stock === false && (
        <p className="text-xs text-muted-foreground">Out of stock</p>
      )}
      {point.in_stock === null && (
        <p className="text-xs text-muted-foreground">Stock unknown</p>
      )}
    </div>
  );
}

export function PriceChartSkeleton({ height = 320 }: { height?: number }) {
  return <Skeleton className="w-full" style={{ height }} data-testid="chart-skeleton" />;
}

export function PriceChart({
  series,
  targetPrice,
  rangeKey,
  currency = "USD",
  height = 320,
  className,
}: PriceChartProps) {
  const [ref, measured] = useElementWidth<HTMLDivElement>();
  const width = measured ?? 640;
  const prices = series.map((p) => p.price);
  const targetInView = isTargetInView(prices, targetPrice);
  const yDomain = computeYDomain(prices, targetPrice);

  if (series.length < 2) {
    return (
      <div
        className={cn(
          "flex items-center justify-center rounded-lg border border-dashed px-4 text-center text-sm text-muted-foreground",
          className,
        )}
        style={{ height }}
      >
        Not enough history yet — check back after the next scrape
      </div>
    );
  }

  return (
    <div
      ref={ref}
      role="figure"
      aria-label="Price history chart"
      className={cn("w-full", className)}
    >
      <p className="sr-only">{summarizeSeries(prices, rangeKey, currency)}</p>
      {targetPrice !== null && !targetInView && (
        <p className="mb-1 text-right text-xs text-accent-target">
          Target {formatMoney(targetPrice, currency)} is{" "}
          {targetPrice > Math.max(...prices) ? "above" : "below"} this range
        </p>
      )}
      <LineChart
        width={width}
        height={height}
        data={series}
        margin={{ top: 8, right: 16, bottom: 4, left: 4 }}
        accessibilityLayer={false}
      >
        <CartesianGrid vertical={false} stroke="hsl(var(--border))" />
        <XAxis
          dataKey="date"
          tickFormatter={(v: string) => formatXTick(v, rangeKey)}
          tickLine={false}
          axisLine={false}
          minTickGap={32}
          tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 12 }}
        />
        <YAxis
          domain={yDomain}
          ticks={computeYTicks(yDomain)}
          tickFormatter={(v: number) => formatYTick(v, currency)}
          tickLine={false}
          axisLine={false}
          width={64}
          tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 12 }}
        />
        {targetPrice !== null && targetInView && (
          <ReferenceLine
            y={targetPrice}
            stroke="hsl(var(--accent-target))"
            strokeDasharray="6 4"
            label={{
              value: `Target ${formatMoney(targetPrice, currency)}`,
              position: "insideTopRight",
              fill: "hsl(var(--accent-target))",
              fontSize: 12,
            }}
          />
        )}
        <Tooltip
          cursor={{ stroke: "hsl(var(--muted-foreground))", strokeDasharray: "3 3" }}
          content={({ active, payload }) =>
            active && payload?.length ? (
              <ChartTooltipContent
                currency={currency}
                point={payload[0]?.payload as TrendPoint | undefined}
              />
            ) : null
          }
        />
        <Line
          type="monotone"
          dataKey="price"
          stroke="hsl(var(--foreground))"
          strokeOpacity={0.8}
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4, fill: "hsl(var(--foreground))" }}
          isAnimationActive={false}
        />
      </LineChart>
    </div>
  );
}
