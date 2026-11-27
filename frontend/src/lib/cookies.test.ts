import { getCookie, getCsrfToken } from "./cookies";

afterEach(() => {
  document.cookie = "pw_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  document.cookie = "other=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
});

describe("cookies", () => {
  it("returns null when absent", () => {
    expect(getCsrfToken()).toBeNull();
  });
  it("reads the csrf cookie among others", () => {
    document.cookie = "other=1; path=/";
    document.cookie = "pw_csrf=abc%20def; path=/";
    expect(getCsrfToken()).toBe("abc def");
    expect(getCookie("other")).toBe("1");
  });
  it("falls back to the raw value on bad encoding", () => {
    document.cookie = "pw_csrf=%E0%A4%A; path=/";
    expect(getCsrfToken()).toBe("%E0%A4%A");
  });
});
