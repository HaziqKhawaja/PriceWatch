import { format } from "date-fns";
import { formatMoney } from "@/lib/format";
import type { RangeKey } from "@/lib/ranges";

/** Parse "yyyy-MM-dd" (optionally with a time part) as a local calendar date, never shifted by timezone. */
export function parseLocalDate(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1);
}

/** X axis tick: "Nov 27" for bounded ranges, "Nov 2026" for all history. */
export function formatXTick(iso: string, rangeKey: RangeKey): string {
  return format(parseLocalDate(iso), rangeKey === "all" ? "MMM yyyy" : "MMM d");
}

/** Tooltip date: "Nov 27, 2026". */
export function formatTooltipDate(iso: string): string {
  return format(parseLocalDate(iso), "MMM d, yyyy");
}

/** Y axis tick: whole dollars from $1,000 up, cents below. */
export function formatYTick(value: number): string {
  if (Math.abs(value) >= 1000) {
    return formatMoney(Math.round(value)).replace(/\.00$/, "");
  }
  return formatMoney(value);
}

/** [min, max] over prices and the target, padded 5% of the span on each side. */
export function computeYDomain(
  prices: number[],
  targetPrice: number | null,
): [number, number] {
  const values = targetPrice === null ? prices : [...prices, targetPrice];
  if (values.length === 0) return [0, 1];
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min;
  const pad = span > 0 ? span * 0.05 : Math.max(Math.abs(max) * 0.05, 1);
  return [Math.max(0, min - pad), max + pad];
}

/** Screen-reader summary of the series. */
export function summarizeSeries(prices: number[], rangeKey: RangeKey): string {
  const period =
    rangeKey === "all"
      ? "over all recorded history"
      : `over the last ${rangeKey.replace("d", "")} days`;
  if (prices.length === 0) return `No price history ${period}.`;
  const last = prices[prices.length - 1]!;
  return `Price ${period}: low ${formatMoney(Math.min(...prices))}, high ${formatMoney(Math.max(...prices))}, currently ${formatMoney(last)}.`;
}
