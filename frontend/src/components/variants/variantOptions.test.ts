import { describe, expect, it } from "vitest";
import type { ProductVariant } from "@/api/queries/variants";
import {
  findVariant,
  isValueDisabled,
  isValueSoldOut,
  selectionFor,
  selectValue,
} from "./variantOptions";

const v = (
  id: string,
  options: string[],
  in_stock: boolean | null = true,
): ProductVariant => ({
  id,
  title: options.join(" / "),
  options,
  price: "10.00",
  url: `https://shop.mock/p?variant=${id}`,
  in_stock,
});

// 4-Person/Sand is missing; 4-Person/Olive is sold out.
const variants = [
  v("1", ["2-Person", "Olive"]),
  v("2", ["2-Person", "Sand"]),
  v("3", ["4-Person", "Olive"], false),
];

describe("variantOptions", () => {
  it("finds a variant only for a full selection", () => {
    expect(findVariant(variants, ["2-Person", "Sand"])?.id).toBe("2");
    expect(findVariant(variants, ["2-Person", null])).toBeNull();
    expect(findVariant(variants, ["4-Person", "Sand"])).toBeNull();
    expect(findVariant(variants, [])).toBeNull();
  });

  it("builds the selection for the current variant", () => {
    expect(selectionFor(variants, 2, "3")).toEqual(["4-Person", "Olive"]);
    expect(selectionFor(variants, 2, null)).toEqual([null, null]);
    expect(selectionFor(variants, 2, "nope")).toEqual([null, null]);
  });

  it("disables values with no variant for the other selections", () => {
    expect(isValueDisabled(variants, ["4-Person", null], 1, "Sand")).toBe(true);
    expect(isValueDisabled(variants, ["4-Person", null], 1, "Olive")).toBe(false);
    expect(isValueDisabled(variants, [null, "Sand"], 0, "4-Person")).toBe(true);
    expect(isValueDisabled(variants, [null, null], 0, "4-Person")).toBe(false);
  });

  it("flags values whose reachable variants are all sold out", () => {
    expect(isValueSoldOut(variants, [null, null], 0, "4-Person")).toBe(true);
    expect(isValueSoldOut(variants, [null, null], 0, "2-Person")).toBe(false);
    expect(isValueSoldOut(variants, ["2-Person", null], 1, "Olive")).toBe(false);
    expect(isValueSoldOut(variants, ["4-Person", null], 1, "Sand")).toBe(false);
  });

  it("drops stale selections in other groups", () => {
    expect(selectValue(variants, ["2-Person", "Sand"], 0, "4-Person")).toEqual([
      "4-Person",
      null,
    ]);
    expect(selectValue(variants, ["2-Person", "Olive"], 0, "4-Person")).toEqual([
      "4-Person",
      "Olive",
    ]);
  });
});
