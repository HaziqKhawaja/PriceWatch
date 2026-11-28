import { describe, expect, it } from "vitest";
import {
  computeYDomain,
  computeYTicks,
  isTargetInView,
  niceStep,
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

  it("formats hourly points in local time", () => {
    const iso = new Date(2026, 10, 27, 15, 5).toISOString();
    expect(formatXTick(iso, "24h")).toBe("3 PM");
    expect(formatTooltipDate(iso)).toBe("Nov 27, 3:05 PM");
    expect(summarizeSeries([1, 2], "24h")).toContain("over the last 24 hours");
  });

  it("formats y ticks", () => {
    expect(formatYTick(39.99)).toBe("$39.99");
    expect(formatYTick(1234.4)).toBe("$1,234");
    expect(formatYTick(140)).toBe("$140");
  });

  it("pads the y domain by 5% including the target", () => {
    // Padded 5%, then rounded out to a nice step.
    expect(computeYDomain([100, 200], null)).toEqual([75, 225]);
    expect(computeYDomain([117.57, 135.29], null)).toEqual([115, 140]);
    // Target in view is included in the domain.
    expect(computeYDomain([100, 200], 50)).toEqual([0, 250]);
    // Target far outside the prices is left off so the line isn't squashed.
    expect(computeYDomain([117.57, 135.29], 999)).toEqual([115, 140]);
    expect(computeYDomain([10, 10], null)).toEqual([9, 11]);
    expect(computeYDomain([], null)).toEqual([0, 1]);
  });

  it("decides whether the target fits on the price scale", () => {
    expect(isTargetInView([117.57, 135.29], 110)).toBe(true);
    expect(isTargetInView([117.57, 135.29], 90)).toBe(true);
    expect(isTargetInView([117.57, 135.29], 999)).toBe(false);
    expect(isTargetInView([117.57, 135.29], 20)).toBe(false);
    expect(isTargetInView([117.57, 135.29], null)).toBe(false);
    expect(isTargetInView([], 10)).toBe(false);
  });

  it("generates nice ticks across the domain", () => {
    expect(computeYTicks([115, 140])).toEqual([115, 120, 125, 130, 135, 140]);
    expect(computeYTicks([75, 225])).toEqual([75, 100, 125, 150, 175, 200, 225]);
    expect(computeYTicks([9, 11])).toEqual([9, 9.5, 10, 10.5, 11]);
  });

  it("rounds steps to 1/2/2.5/5 × 10^n", () => {
    expect([0.4, 3.9, 22, 27.5, 70, 0].map(niceStep)).toEqual([0.5, 5, 25, 50, 100, 1]);
  });

  it("summarizes a series", () => {
    expect(summarizeSeries([40, 34.99, 39.99], "90d")).toBe(
      "Price over the last 90 days: low $34.99, high $40.00, currently $39.99.",
    );
    expect(summarizeSeries([1, 2], "all")).toContain("over all recorded history");
    expect(summarizeSeries([], "7d")).toContain("No price history");
  });
});
