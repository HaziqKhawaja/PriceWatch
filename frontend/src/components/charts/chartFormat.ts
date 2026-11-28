import { format } from "date-fns";
import { formatMoney, type Currency } from "@/lib/format";
import type { RangeKey } from "@/lib/ranges";

/** Parse "yyyy-MM-dd" (optionally with a time part) as a local calendar date, never shifted by timezone. */
export function parseLocalDate(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1);
}

/** Whether a point's date carries a time (hourly ranges send full ISO timestamps). */
function hasTime(iso: string): boolean {
  return iso.length > 10 && iso.includes("T");
}

/** X axis tick: "3 PM" for 24h, "Nov 27" for bounded ranges, "Nov 2026" for all history. */
export function formatXTick(iso: string, rangeKey: RangeKey): string {
  if (rangeKey === "24h" && hasTime(iso)) return format(new Date(iso), "h a");
  return format(parseLocalDate(iso), rangeKey === "all" ? "MMM yyyy" : "MMM d");
}

/** Tooltip date: "Nov 27, 2026", or "Nov 27, 3:05 PM" for timestamped points (local time). */
export function formatTooltipDate(iso: string): string {
  if (hasTime(iso)) return format(new Date(iso), "MMM d, h:mm a");
  return format(parseLocalDate(iso), "MMM d, yyyy");
}

/** Y axis tick: whole dollars from 1,000 up, cents below. */
export function formatYTick(value: number, currency: Currency = "USD"): string {
  if (Math.abs(value) >= 1000 || Number.isInteger(value)) {
    return formatMoney(Math.round(value), currency).replace(/\.00$/, "");
  }
  return formatMoney(value, currency);
}

/**
 * Whether the target is close enough to the prices to draw on the same scale.
 * A target far outside the price range (e.g. $999 on a $130 item) would squash
 * the price line flat, so it is left off the axis and mentioned in text instead.
 */
export function isTargetInView(prices: number[], targetPrice: number | null): boolean {
  if (targetPrice === null || prices.length === 0) return false;
  const min = Math.min(...prices);
  const max = Math.max(...prices);
  const reach = Math.max(max - min, max * 0.25);
  return targetPrice >= min - reach && targetPrice <= max + reach;
}

/** Round a raw step up to 1, 2, 2.5 or 5 × 10^n for readable axis ticks. */
export function niceStep(raw: number): number {
  if (!(raw > 0) || !Number.isFinite(raw)) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const n = raw / magnitude;
  const nice = n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10;
  return nice * magnitude;
}

/**
 * [min, max] over prices and the target (when in view), padded 5% of the span on
 * each side, then widened to whole multiples of a nice step (about 5 intervals)
 * so tick labels land on round values.
 */
export function computeYDomain(
  prices: number[],
  targetPrice: number | null,
): [number, number] {
  const values =
    targetPrice !== null && isTargetInView(prices, targetPrice)
      ? [...prices, targetPrice]
      : prices;
  if (values.length === 0) return [0, 1];
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min;
  const pad = span > 0 ? span * 0.05 : Math.max(Math.abs(max) * 0.05, 1);
  const lo = Math.max(0, min - pad);
  const hi = max + pad;
  const step = niceStep((hi - lo) / 5);
  return [Math.max(0, Math.floor(lo / step) * step), Math.ceil(hi / step) * step];
}

/** Evenly spaced ticks on nice values across a domain from computeYDomain. */
export function computeYTicks([lo, hi]: [number, number]): number[] {
  // Aim for ~6 intervals; the domain's own step (≈5 intervals) may be coarser.
  const step = niceStep((hi - lo) / 6);
  const ticks: number[] = [];
  // Round to the step's precision to avoid float drift (0.1 + 0.2 ...).
  const decimals = Math.max(0, -Math.floor(Math.log10(step)) + 1);
  for (let v = lo; v <= hi + step / 1000; v += step)
    ticks.push(Number(v.toFixed(decimals)));
  return ticks;
}

/** Screen-reader summary of the series. */
export function summarizeSeries(
  prices: number[],
  rangeKey: RangeKey,
  currency: Currency = "USD",
): string {
  const period =
    rangeKey === "all"
      ? "over all recorded history"
      : rangeKey === "24h"
        ? "over the last 24 hours"
        : `over the last ${rangeKey.replace("d", "")} days`;
  if (prices.length === 0) return `No price history ${period}.`;
  const last = prices[prices.length - 1]!;
  return `Price ${period}: low ${formatMoney(Math.min(...prices), currency)}, high ${formatMoney(Math.max(...prices), currency)}, currently ${formatMoney(last, currency)}.`;
}
