import type { ProductVariant } from "@/api/queries/variants";

/** One entry per option group; null = nothing chosen yet. */
export type Selection = Array<string | null>;

function matches(
  variant: ProductVariant,
  selection: Selection,
  skipGroup: number | null = null,
): boolean {
  return selection.every(
    (value, i) => i === skipGroup || value === null || variant.options[i] === value,
  );
}

/** The variant whose options equal a full selection, or null when incomplete/none. */
export function findVariant(
  variants: ProductVariant[],
  selection: Selection,
): ProductVariant | null {
  if (selection.length === 0 || selection.some((v) => v === null)) return null;
  return variants.find((v) => matches(v, selection)) ?? null;
}

/** Selection for the variant with `variantId` (all null when unknown). */
export function selectionFor(
  variants: ProductVariant[],
  groupCount: number,
  variantId: string | null,
): Selection {
  const current = variants.find((v) => v.id === variantId);
  return Array.from({ length: groupCount }, (_, i) => current?.options[i] ?? null);
}

/** True when no variant combines `value` (in `group`) with the other groups' selections. */
export function isValueDisabled(
  variants: ProductVariant[],
  selection: Selection,
  group: number,
  value: string,
): boolean {
  return !variants.some(
    (v) => v.options[group] === value && matches(v, selection, group),
  );
}

/** True when every variant that `value` could lead to is out of stock. */
export function isValueSoldOut(
  variants: ProductVariant[],
  selection: Selection,
  group: number,
  value: string,
): boolean {
  const candidates = variants.filter(
    (v) => v.options[group] === value && matches(v, selection, group),
  );
  return candidates.length > 0 && candidates.every((v) => v.in_stock === false);
}

/** Choose `value` in `group`, dropping other selections that no variant supports any more. */
export function selectValue(
  variants: ProductVariant[],
  selection: Selection,
  group: number,
  value: string,
): Selection {
  const next = [...selection];
  next[group] = value;
  for (let i = 0; i < next.length; i++) {
    if (i === group || next[i] === null) continue;
    const kept = [...next];
    if (!variants.some((v) => matches(v, kept))) next[i] = null;
  }
  return next;
}
