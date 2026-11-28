import { describe, expect, it } from "vitest";
import {
  DEFAULT_RANGE,
  MAX_TREND_DAYS,
  parseRange,
  rangeDays,
  rangeHours,
} from "./ranges";

describe("ranges", () => {
  it.each([
    ["7d", "7d"],
    ["all", "all"],
    [null, DEFAULT_RANGE],
    ["1y", DEFAULT_RANGE],
    ["", DEFAULT_RANGE],
  ])("parseRange(%s) → %s", (raw, expected) => {
    expect(parseRange(raw)).toBe(expected);
  });

  it("maps ranges to trend days, with 'all' at the API maximum", () => {
    expect(rangeDays("24h")).toBe(1);
    expect(rangeHours("24h")).toBe(24);
    expect(rangeHours("7d")).toBeUndefined();
    expect(parseRange("24h")).toBe("24h");
    expect(rangeDays("7d")).toBe(7);
    expect(rangeDays("30d")).toBe(30);
    expect(rangeDays("90d")).toBe(90);
    expect(rangeDays("all")).toBe(MAX_TREND_DAYS);
  });
});
