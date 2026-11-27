import axe, { type RunOptions } from "axe-core";

/**
 * Runs axe-core against `container` and throws a readable list of violations.
 * jsdom can't compute layout/colour, so `color-contrast` is disabled (contrast is
 * checked from the CSS tokens in contrast.test.ts) and the page-level `region`
 * rule is off because tests render components, not whole documents.
 */
export async function expectNoAxeViolations(
  container: Element,
  options: RunOptions = {},
): Promise<void> {
  const results = await axe.run(container, {
    ...options,
    rules: {
      "color-contrast": { enabled: false },
      region: { enabled: false },
      ...options.rules,
    },
  });
  if (results.violations.length === 0) return;
  const report = results.violations
    .map((v) => {
      const targets = v.nodes.map((n) => `    - ${n.target.join(" ")}`).join("\n");
      return `${v.id} (${v.impact ?? "n/a"}): ${v.help}\n${targets}`;
    })
    .join("\n");
  throw new Error(`axe found ${results.violations.length} violation(s):\n${report}`);
}
