import { formatMoney, formatPercent } from "./format";

describe("formatMoney", () => {
  it("formats strings and numbers", () => {
    expect(formatMoney("39.99")).toBe("$39.99");
    expect(formatMoney(1234.5)).toBe("$1,234.50");
  });
  it("returns an em dash for null, undefined, empty and invalid", () => {
    for (const v of [null, undefined, "", "abc", NaN]) expect(formatMoney(v)).toBe("—");
  });
});

describe("formatPercent", () => {
  it("uses explicit plus and true minus with one decimal", () => {
    expect(formatPercent(3)).toBe("+3.0%");
    expect(formatPercent(-11.11)).toBe("−11.1%");
  });
  it("shows zero (and values rounding to zero) without a sign", () => {
    expect(formatPercent(0)).toBe("0.0%");
    expect(formatPercent(-0.04)).toBe("0.0%");
  });
  it("returns an em dash for null/undefined/non-finite", () => {
    expect(formatPercent(null)).toBe("—");
    expect(formatPercent(undefined)).toBe("—");
    expect(formatPercent(Infinity)).toBe("—");
  });
});
