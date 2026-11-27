import { safeNext } from "./safeNext";

describe("safeNext", () => {
  it.each([
    "/",
    "/notifications",
    "/products/3",
    "/products/3?tab=history#x",
    "/a?b=c&d=e",
  ])("accepts %s", (path) => {
    expect(safeNext(path)).toBe(path);
  });

  it.each([
    null,
    undefined,
    "",
    "products",
    "https://evil.com",
    "http://evil.com/x",
    "javascript:alert(1)",
    "//evil.com",
    "///evil.com",
    "/\\evil.com",
    "/ok\\evil",
    "/a\nb",
    "/a\tb",
    "/a\u0000b",
    "/a\u007fb",
    "\\\\evil.com",
  ])("rejects %j", (raw) => {
    expect(safeNext(raw)).toBe("/");
  });
});
