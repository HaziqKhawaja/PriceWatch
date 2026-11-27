import { act, renderHook } from "@testing-library/react";
import { applyTheme, getTheme, resolveTheme, setTheme, useTheme } from "./theme";

function mockDark(matches: boolean) {
  window.matchMedia = ((q: string) => ({
    matches,
    media: q,
  })) as unknown as typeof window.matchMedia;
}

describe("theme", () => {
  beforeEach(() => mockDark(false));

  it("defaults to system and ignores invalid stored values", () => {
    expect(getTheme()).toBe("system");
    localStorage.setItem("pw-theme", "purple");
    expect(getTheme()).toBe("system");
  });

  it("persists and applies the dark class", () => {
    setTheme("dark");
    expect(localStorage.getItem("pw-theme")).toBe("dark");
    expect(document.documentElement).toHaveClass("dark");
    setTheme("light");
    expect(document.documentElement).not.toHaveClass("dark");
  });

  it("system follows prefers-color-scheme", () => {
    mockDark(true);
    expect(resolveTheme("system")).toBe("dark");
    applyTheme("system");
    expect(document.documentElement).toHaveClass("dark");
  });

  it("survives unavailable storage", () => {
    const get = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const set = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(getTheme()).toBe("system");
    expect(() => setTheme("dark")).not.toThrow();
    expect(document.documentElement).toHaveClass("dark");
    get.mockRestore();
    set.mockRestore();
  });

  it("useTheme reflects updates", () => {
    const { result } = renderHook(() => useTheme());
    expect(result.current.theme).toBe("system");
    act(() => result.current.setTheme("dark"));
    expect(result.current.theme).toBe("dark");
  });
});
