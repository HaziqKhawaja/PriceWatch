import type { ReactElement } from "react";
import { Line, LineChart, YAxis } from "recharts";
import { formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

export interface SparklinePoint {
  date: string;
  price: number;
}

export interface SparklineProps {
  points: SparklinePoint[];
  pctChange: number | null;
  width?: number;
  height?: number;
  className?: string;
}

function trendLabel(pctChange: number | null, hasData: boolean): string {
  if (!hasData || pctChange === null) return "no data yet";
  const abs = formatPercent(Math.abs(pctChange));
  if (Number(Math.abs(pctChange).toFixed(1)) === 0) return "flat";
  return `${pctChange < 0 ? "down" : "up"} ${abs.replace("+", "")}`;
}

function strokeFor(pctChange: number | null): string {
  if (pctChange !== null && pctChange < 0) return "hsl(var(--price-down))";
  if (pctChange !== null && pctChange > 0) return "hsl(var(--price-up))";
  return "hsl(var(--muted-foreground))";
}

export function Sparkline({
  points,
  pctChange,
  width = 120,
  height = 32,
  className,
}: SparklineProps) {
  const hasData = points.length >= 2;
  const label = `30-day trend: ${trendLabel(pctChange, hasData)}`;

  if (!hasData) {
    return (
      <div
        role="img"
        aria-label="30-day trend: no data yet"
        className={cn("flex items-center text-muted-foreground", className)}
        style={{ height }}
      >
        <span aria-hidden="true">—</span>
      </div>
    );
  }

  const stroke = strokeFor(pctChange);
  const last = points.length - 1;
  const renderDot = (props: { cx?: number; cy?: number; index?: number }) =>
    props.index === last ? (
      <circle key="last" cx={props.cx} cy={props.cy} r={2.5} fill={stroke} />
    ) : (
      <g key={`d-${props.index}`} />
    );

  return (
    <div role="img" aria-label={label} className={cn("inline-block", className)}>
      <LineChart
        width={width}
        height={height}
        data={points}
        margin={{ top: 4, right: 4, bottom: 4, left: 4 }}
        accessibilityLayer={false}
      >
        <YAxis hide domain={["dataMin", "dataMax"]} />
        <Line
          type="monotone"
          dataKey="price"
          stroke={stroke}
          strokeWidth={1.5}
          dot={renderDot as unknown as (p: unknown) => ReactElement}
          activeDot={false}
          isAnimationActive={false}
        />
      </LineChart>
    </div>
  );
}
