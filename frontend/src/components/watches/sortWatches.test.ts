import { describe, expect, it } from "vitest";
import type { WatchSummary } from "@/api/queries/watches";
import { sortWatches } from "./sortWatches";

function w(
  id: number,
  title: string,
  over: Partial<WatchSummary> = {},
  price: string | null = "10.00",
  pct: number | null = 0,
): WatchSummary {
  return {
    id,
    product_id: id,
    product: {
      id,
      title,
      url: "u",
      currency: "USD",
      current_price: price,
      in_stock: true,
      image_url: null,
      scrape_status: "ok",
      scrape_error_code: null,
      scrape_error: null,
      next_scrape_at: null,
      supports_variants: false,
    },
    target_price: null,
    notify_on_restock: false,
    notify_by_email: false,
    webhook_url: null,
    active: true,
    price_alert_active: false,
    created_at: "2026-11-01T00:00:00Z",
    retailer: { id: 1, name: "R", domain: "r" },
    last_scraped_at: null,
    trend: { days: 30, points: [], pct_change: pct, is_all_time_low: null },
    ...over,
  };
}

const ids = (l: WatchSummary[]) => l.map((x) => x.id);

describe("sortWatches", () => {
  const paused = w(1, "A", { active: false });
  const target = w(2, "Z", { price_alert_active: true });
  const active = w(3, "M");
  const active2 = w(4, "B");

  it("default: at target, active, paused, then title", () => {
    expect(ids(sortWatches([paused, active, target, active2], null))).toEqual([
      2, 4, 3, 1,
    ]);
  });

  it("sorts by product title both ways", () => {
    expect(
      ids(sortWatches([target, active, active2], { key: "product", dir: "asc" })),
    ).toEqual([4, 3, 2]);
    expect(
      ids(sortWatches([target, active, active2], { key: "product", dir: "desc" })),
    ).toEqual([2, 3, 4]);
  });

  it("sorts price with nulls last", () => {
    const a = w(1, "A", {}, "5.00");
    const b = w(2, "B", {}, null);
    const c = w(3, "C", {}, "2.00");
    expect(ids(sortWatches([a, b, c], { key: "price", dir: "asc" }))).toEqual([3, 1, 2]);
    expect(ids(sortWatches([a, b, c], { key: "price", dir: "desc" }))).toEqual([1, 3, 2]);
  });

  it("sorts by change and status", () => {
    const a = w(1, "A", {}, "1", -5);
    const b = w(2, "B", {}, "1", 4);
    const c = w(3, "C", {}, "1", null);
    expect(ids(sortWatches([b, c, a], { key: "change", dir: "asc" }))).toEqual([1, 2, 3]);
    expect(ids(sortWatches([paused, target], { key: "status", dir: "desc" }))).toEqual([
      1, 2,
    ]);
  });
});
