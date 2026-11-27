import { describe, expect, it } from "vitest";
import {
  computeYDomain,
  formatTooltipDate,
  formatXTick,
  formatYTick,
  parseLocalDate,
  summarizeSeries,
} from "./chartFormat";

describe("chartFormat", () => {
  it("parses dates as local calendar days", () => {
    const d = parseLocalDate("2026-11-27");
    expect([d.getFullYear(), d.getMonth(), d.getDate()]).toEqual([2026, 10, 27]);
  });

  it("formats x ticks per range", () => {
    expect(formatXTick("2026-11-27", "90d")).toBe("Nov 27");
    expect(formatXTick("2026-11-27", "7d")).toBe("Nov 27");
    expect(formatXTick("2026-11-27", "all")).toBe("Nov 2026");
    expect(formatTooltipDate("2026-11-01")).toBe("Nov 1, 2026");
  });

  it("formats y ticks", () => {
    expect(formatYTick(39.99)).toBe("$39.99");
    expect(formatYTick(1234.4)).toBe("$1,234");
  });

  it("pads the y domain by 5% including the target", () => {
    expect(computeYDomain([100, 200], null)).toEqual([95, 205]);
    const [lo, hi] = computeYDomain([100, 200], 50);
    expect(lo).toBeCloseTo(42.5);
    expect(hi).toBeCloseTo(207.5);
    expect(computeYDomain([10, 10], null)).toEqual([9, 11]);
    expect(computeYDomain([], null)).toEqual([0, 1]);
  });

  it("summarizes a series", () => {
    expect(summarizeSeries([40, 34.99, 39.99], "90d")).toBe(
      "Price over the last 90 days: low $34.99, high $40.00, currently $39.99.",
    );
    expect(summarizeSeries([1, 2], "all")).toContain("over all recorded history");
    expect(summarizeSeries([], "7d")).toContain("No price history");
  });
});
