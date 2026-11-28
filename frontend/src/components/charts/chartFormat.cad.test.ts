import { describe, expect, it } from "vitest";
import { formatYTick, summarizeSeries } from "./chartFormat";

describe("chartFormat in CAD", () => {
  it("prefixes y ticks with CA$", () => {
    expect(formatYTick(1500, "CAD")).toBe("CA$1,500");
    expect(formatYTick(12.5, "CAD")).toBe("CA$12.50");
  });
  it("summarizes a series in CAD", () => {
    expect(summarizeSeries([10, 20, 15], "30d", "CAD")).toBe(
      "Price over the last 30 days: low CA$10.00, high CA$20.00, currently CA$15.00.",
    );
  });
});
