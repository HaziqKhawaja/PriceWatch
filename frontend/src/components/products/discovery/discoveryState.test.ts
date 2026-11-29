import { describe, expect, it } from "vitest";
import type { DiscoveredItem } from "@/api/queries/discovery";
import {
  applySelectAll,
  buildAddItems,
  displayPrice,
  filterItems,
  findVariant,
  hasVariants,
  canSuggest,
  isSelectable,
  looksLikeUrlOrDomain,
  normalizeStoreUrl,
  rateLimitMessage,
  selectAllState,
  sortItems,
  type SelectionContext,
} from "./discoveryState";

function item(key: string, over: Partial<DiscoveredItem> = {}): DiscoveredItem {
  return {
    key,
    url: `https://shop.test/p/${key}`,
    title: `Item ${key}`,
    image_url: null,
    price: "10.00",
    price_max: null,
    currency: "USD",
    in_stock: true,
    variants: null,
    watching: false,
    product_id: null,
    ...over,
  };
}

const variantItem = item("v", {
  price: "5.00",
  price_max: "9.00",
  variants: [
    { id: "a", title: "Small", price: "5.00", in_stock: true },
    { id: "b", title: "Large", price: "9.00", in_stock: false },
  ],
});
const none: SelectionContext = { watched: new Set(), variantChoice: {} };

describe("normalizeStoreUrl", () => {
  it.each([
    ["https://store.com/collections/sale", "https://store.com/collections/sale"],
    ["  http://store.com ", "http://store.com"],
    ["anker.com", "https://anker.com"],
    ["shop.example.com/collections/x?a=1", "https://shop.example.com/collections/x?a=1"],
    ["shopalpha.mock:8080/catalog", "https://shopalpha.mock:8080/catalog"],
  ])("accepts %j", (raw, out) => expect(normalizeStoreUrl(raw)).toBe(out));

  it.each(["", "anker", "two words.com", "ftp://x.com", "https://", "http://:80"])(
    "rejects %j",
    (raw) => expect(normalizeStoreUrl(raw)).toBeNull(),
  );
});

describe("rateLimitMessage", () => {
  it("rounds up to minutes with singular/plural", () => {
    expect(rateLimitMessage(30)).toContain("in 1 minute.");
    expect(rateLimitMessage(61)).toContain("in 2 minutes.");
    expect(rateLimitMessage(600)).toContain("in 10 minutes.");
  });
});

describe("variants and price", () => {
  it("detects variants and picks the chosen price", () => {
    expect(hasVariants(variantItem)).toBe(true);
    expect(hasVariants(item("x"))).toBe(false);
    expect(findVariant(variantItem, "b")?.title).toBe("Large");
    expect(displayPrice(variantItem)).toBe("5.00");
    expect(displayPrice(variantItem, "b")).toBe("9.00");
    expect(displayPrice(item("n", { price: null }))).toBeNull();
  });
});

describe("filter and sort", () => {
  const items = [
    item("1", { title: "Zebra", price: "30.00" }),
    item("2", { title: "apple", price: null }),
    item("3", { title: "Mango", price: "10.00" }),
  ];
  it("filters case-insensitively", () => {
    expect(filterItems(items, "  MAN ").map((i) => i.key)).toEqual(["3"]);
    expect(filterItems(items, "")).toBe(items);
  });
  it("sorts with null prices last in both directions", () => {
    const keys = (s: Parameters<typeof sortItems>[1]) =>
      sortItems(items, s).map((i) => i.key);
    expect(keys("default")).toEqual(["1", "2", "3"]);
    expect(keys("price-asc")).toEqual(["3", "1", "2"]);
    expect(keys("price-desc")).toEqual(["1", "3", "2"]);
    expect(keys("name")).toEqual(["2", "3", "1"]);
  });
  it("keeps equal null prices stable", () => {
    const two = [item("a", { price: null }), item("b", { price: null })];
    expect(sortItems(two, "price-asc").map((i) => i.key)).toEqual(["a", "b"]);
  });
});

describe("selection", () => {
  const items = [
    item("1"),
    item("2", { watching: true }),
    variantItem,
    item("3", { price: null }),
  ];

  it("excludes watching and unchosen-variant items", () => {
    expect(items.map((i) => isSelectable(i, none))).toEqual([true, false, false, true]);
    const chosen = { watched: new Set(["1"]), variantChoice: { v: "a" } };
    expect(items.map((i) => isSelectable(i, chosen))).toEqual([false, false, true, true]);
  });

  it("computes select-all state and applies it to selectable items only", () => {
    expect(selectAllState(items, new Set(), none)).toBe("none");
    expect(selectAllState(items, new Set(["1"]), none)).toBe("some");
    const all = applySelectAll(items, new Set(["x"]), none, "some");
    expect([...all].sort()).toEqual(["1", "3", "x"]);
    expect(selectAllState(items, all, none)).toBe("all");
    expect([...applySelectAll(items, all, none, "all")]).toEqual(["x"]);
  });

  it("builds request items with variant ids in grid order", () => {
    expect(buildAddItems(items, new Set(["v", "3"]), { v: "b" })).toEqual([
      { key: "v", variant_id: "b" },
      { key: "3" },
    ]);
  });
});

describe("looksLikeUrlOrDomain / canSuggest", () => {
  it.each([
    "https://anker.com",
    "anker.com",
    "shop.anker.com/collections/x",
    "ANKER.CA/x",
  ])("treats %s as a URL or domain", (text) => {
    expect(looksLikeUrlOrDomain(text)).toBe(true);
    expect(canSuggest(text)).toBe(false);
  });

  it.each(["anker", "best buy", "a.b"])("treats %s as a name", (text) => {
    expect(looksLikeUrlOrDomain(text)).toBe(false);
  });

  it("needs at least 2 trimmed characters", () => {
    expect(canSuggest("a")).toBe(false);
    expect(canSuggest(" a ")).toBe(false);
    expect(canSuggest("an")).toBe(true);
    expect(canSuggest("best buy")).toBe(true);
  });
});
