import {
  currencyPrefix,
  formatCountdown,
  formatDateTime,
  formatMoney,
  formatPercent,
  formatRelativeTime,
} from "./format";

describe("formatMoney", () => {
  it("formats strings and numbers", () => {
    expect(formatMoney("39.99")).toBe("$39.99");
    expect(formatMoney(1234.5)).toBe("$1,234.50");
  });
  it("formats CAD with a CA$ prefix and defaults to USD", () => {
    expect(formatMoney("1234.5", "CAD")).toBe("CA$1,234.50");
    expect(formatMoney(39.99, "USD")).toBe("$39.99");
    expect(formatMoney(null, "CAD")).toBe("—");
  });
  it("exposes the currency prefix", () => {
    expect(currencyPrefix("USD")).toBe("$");
    expect(currencyPrefix("CAD")).toBe("CA$");
    expect(currencyPrefix()).toBe("$");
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

describe("formatRelativeTime", () => {
  const now = new Date("2026-11-27T12:00:00Z");
  it("formats past times", () => {
    expect(formatRelativeTime("2026-11-27T10:00:00Z", now)).toBe("2h ago");
    expect(formatRelativeTime("2026-11-27T11:30:00Z", now)).toBe("30m ago");
    expect(formatRelativeTime("2026-11-25T12:00:00Z", now)).toBe("2d ago");
  });
  it("says just now under a minute", () => {
    expect(formatRelativeTime("2026-11-27T11:59:30Z", now)).toBe("just now");
  });
  it("returns an em dash for null/invalid", () => {
    expect(formatRelativeTime(null, now)).toBe("—");
    expect(formatRelativeTime(undefined, now)).toBe("—");
    expect(formatRelativeTime("nope", now)).toBe("—");
  });
});

describe("formatDateTime", () => {
  it("formats an absolute local date and time", () => {
    expect(formatDateTime("2026-11-27T12:00:00")).toBe("Nov 27, 2026, 12:00 PM");
  });
  it("returns an em dash for null/invalid", () => {
    expect(formatDateTime(null)).toBe("—");
    expect(formatDateTime("nope")).toBe("—");
  });
});

describe("formatCountdown", () => {
  const now = new Date("2026-11-27T12:00:00Z");
  it("formats days, hours, minutes and seconds", () => {
    expect(formatCountdown("2026-11-29T15:04:00Z", now)).toBe("2d 3h 04m");
    expect(formatCountdown("2026-11-27T17:03:09Z", now)).toBe("5h 03m 09s");
    expect(formatCountdown("2026-11-27T12:12:05Z", now)).toBe("12m 05s");
    expect(formatCountdown("2026-11-27T12:00:42Z", now)).toBe("42s");
  });
  it("returns null when due, past, null or invalid", () => {
    expect(formatCountdown("2026-11-27T12:00:00Z", now)).toBeNull();
    expect(formatCountdown("2026-11-27T11:00:00Z", now)).toBeNull();
    expect(formatCountdown(null, now)).toBeNull();
    expect(formatCountdown("nope", now)).toBeNull();
  });
});
