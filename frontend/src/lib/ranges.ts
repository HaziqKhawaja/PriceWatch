export type RangeKey = "24h" | "7d" | "30d" | "90d" | "all";

export interface RangeOption {
  key: RangeKey;
  label: string;
  /** `days` sent to /trends and the CSV export; null = no limit (CSV omits it, trends uses 3650). */
  days: number | null;
  /** When set, /trends returns raw snapshots from the last N hours instead of daily points. */
  hours?: number;
}

export const RANGES: readonly RangeOption[] = [
  { key: "24h", label: "24H", days: 1, hours: 24 },
  { key: "7d", label: "7D", days: 7 },
  { key: "30d", label: "30D", days: 30 },
  { key: "90d", label: "90D", days: 90 },
  { key: "all", label: "All", days: null },
];

export const DEFAULT_RANGE: RangeKey = "90d";
/** API maximum for `days`, used for the "All" range on /trends. */
export const MAX_TREND_DAYS = 3650;

export function parseRange(raw: string | null | undefined): RangeKey {
  return RANGES.some((r) => r.key === raw) ? (raw as RangeKey) : DEFAULT_RANGE;
}

export function rangeDays(key: RangeKey): number {
  return RANGES.find((r) => r.key === key)?.days ?? MAX_TREND_DAYS;
}

/** `hours` for /trends, or undefined for the daily ranges. */
export function rangeHours(key: RangeKey): number | undefined {
  return RANGES.find((r) => r.key === key)?.hours;
}
