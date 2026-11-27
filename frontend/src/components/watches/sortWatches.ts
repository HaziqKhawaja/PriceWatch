import type { WatchSummary } from "@/api/queries/watches";

export type SortKey = "product" | "price" | "change" | "status";
export type SortDir = "asc" | "desc";
export interface SortState {
  key: SortKey;
  dir: SortDir;
}

/** 0 = at target, 1 = active, 2 = paused. */
export function statusRank(w: WatchSummary): number {
  if (!w.active) return 2;
  return w.price_alert_active ? 0 : 1;
}

const byTitle = (a: WatchSummary, b: WatchSummary) =>
  a.product.title.localeCompare(b.product.title);

function compareNullable(a: number | null, b: number | null): number {
  // nulls always last regardless of direction handled by caller
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return a - b;
}

function value(w: WatchSummary, key: SortKey): number | null {
  if (key === "price")
    return w.product.current_price === null ? null : Number(w.product.current_price);
  if (key === "change") return w.trend.pct_change;
  return statusRank(w);
}

export function sortWatches(
  items: WatchSummary[],
  sort: SortState | null,
): WatchSummary[] {
  const copy = [...items];
  if (!sort) {
    return copy.sort((a, b) => statusRank(a) - statusRank(b) || byTitle(a, b));
  }
  const sign = sort.dir === "asc" ? 1 : -1;
  return copy.sort((a, b) => {
    if (sort.key === "product") return sign * byTitle(a, b);
    const va = value(a, sort.key);
    const vb = value(b, sort.key);
    if (va === null || vb === null) return compareNullable(va, vb);
    return sign * (va - vb) || byTitle(a, b);
  });
}
