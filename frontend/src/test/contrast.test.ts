/// <reference types="node" />
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// Vitest stubs out CSS imports (even ?raw), so read the file directly.
const css = readFileSync(resolve(process.cwd(), "src/index.css"), "utf8");

function block(selector: RegExp): Record<string, string> {
  const m = selector.exec(css);
  if (!m) throw new Error(`selector ${selector} not found`);
  const start = css.indexOf("{", m.index) + 1;
  const end = css.indexOf("}", start);
  const tokens: Record<string, string> = {};
  for (const t of css
    .slice(start, end)
    .matchAll(/--([a-z-]+):\s*([\d.]+)\s+([\d.]+)%\s+([\d.]+)%;/g)) {
    tokens[t[1]!] = `${t[2]} ${t[3]} ${t[4]}`;
  }
  return tokens;
}

/** Light tokens are the base; `.dark` overrides them. */
const light = block(/:root\s*\{/);
const themes: Record<string, Record<string, string>> = {
  light,
  dark: { ...light, ...block(/\.dark\s*\{/) },
};

function hslToRgb(token: string): [number, number, number] {
  const [h, s, l] = token.split(" ").map(Number) as [number, number, number];
  const sat = s / 100;
  const lig = l / 100;
  const k = (n: number) => (n + h / 30) % 12;
  const a = sat * Math.min(lig, 1 - lig);
  const f = (n: number) =>
    lig - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return [f(0), f(8), f(4)];
}

function luminance(token: string): number {
  const [r, g, b] = hslToRgb(token).map((c) =>
    c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4,
  ) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

const TEXT_PAIRS: [string, string][] = [
  ["foreground", "background"],
  ["muted-foreground", "background"],
  ["muted-foreground", "muted"],
  ["muted-foreground", "card"],
  ["muted-foreground", "accent"],
  ["primary-foreground", "primary"],
  ["secondary-foreground", "secondary"],
  ["accent-foreground", "accent"],
  ["card-foreground", "card"],
  ["popover-foreground", "popover"],
  ["destructive", "background"],
  ["destructive", "card"],
  ["destructive-foreground", "destructive"],
  ["price-down", "background"],
  ["background", "price-down"], // white/dark text on the all-time-low badge
  ["price-down", "card"],
  ["price-up", "background"],
  ["price-up", "card"],
  ["accent-target", "background"],
  ["stock-out", "background"],
];

const UI_PAIRS: [string, string][] = [
  ["ring", "background"],
  ["primary", "background"],
];

describe.each(Object.keys(themes))("%s theme contrast", (name) => {
  const t = themes[name]!;
  it.each(TEXT_PAIRS)("%s on %s is at least 4.5:1", (fg, bg) => {
    expect(contrast(t[fg]!, t[bg]!)).toBeGreaterThanOrEqual(4.5);
  });
  it.each(UI_PAIRS)("%s vs %s (UI component) is at least 3:1", (fg, bg) => {
    expect(contrast(t[fg]!, t[bg]!)).toBeGreaterThanOrEqual(3);
  });
});
