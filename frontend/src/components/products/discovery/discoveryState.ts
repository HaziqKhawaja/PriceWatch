import type {
  DiscoveredItem,
  DiscoveredVariant,
  DiscoveryAddItem,
} from "@/api/queries/discovery";

export type SortKey = "default" | "price-asc" | "price-desc" | "name";

export const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: "default", label: "Default order" },
  { value: "price-asc", label: "Price low→high" },
  { value: "price-desc", label: "Price high→low" },
  { value: "name", label: "Name A→Z" },
];

export const INVALID_STORE_URL_MESSAGE = "Pick a store from the list or paste its URL";

const URL_LIKE_RE = /^[^\s]+\.[a-z]{2,}(\/.*)?$/i;

/** Mirrors the backend: such text is a URL/domain, so no name suggestions are fetched. */
export function looksLikeUrlOrDomain(text: string): boolean {
  const value = text.trim();
  return value.includes("://") || URL_LIKE_RE.test(value);
}

/** Should the typed text query company-name suggestions? (>= 2 chars, not URL-like.) */
export function canSuggest(text: string): boolean {
  const value = text.trim();
  return value.length >= 2 && !looksLikeUrlOrDomain(value);
}

const DOMAIN_RE = /^[a-z0-9-]+(\.[a-z0-9-]+)+(:\d+)?([/?#]\S*)?$/i;

/** Accept a full http(s) URL or a bare domain (prefixed with https://); otherwise null. */
export function normalizeStoreUrl(raw: string): string | null {
  const value = raw.trim();
  if (/^https?:\/\//i.test(value)) {
    try {
      return new URL(value).hostname ? value : null;
    } catch {
      return null;
    }
  }
  return DOMAIN_RE.test(value) ? `https://${value}` : null;
}

/** "Try again in N minutes." copy for a 429, from Retry-After seconds. */
export function rateLimitMessage(retryAfterSeconds: number): string {
  const minutes = Math.max(1, Math.ceil(retryAfterSeconds / 60));
  return `You've browsed a lot of stores recently. Try again in ${minutes} ${
    minutes === 1 ? "minute" : "minutes"
  }.`;
}

export function hasVariants(item: DiscoveredItem): boolean {
  return (item.variants?.length ?? 0) > 0;
}

export function findVariant(
  item: DiscoveredItem,
  variantId: string | undefined,
): DiscoveredVariant | undefined {
  return item.variants?.find((v) => v.id === variantId);
}

/** Price shown for the card: the chosen variant's, else the item's own (min) price. */
export function displayPrice(item: DiscoveredItem, variantId?: string): string | null {
  return findVariant(item, variantId)?.price ?? item.price;
}

export function filterItems(items: DiscoveredItem[], query: string): DiscoveredItem[] {
  const q = query.trim().toLowerCase();
  if (!q) return items;
  return items.filter((i) => i.title.toLowerCase().includes(q));
}

export function sortItems(items: DiscoveredItem[], sort: SortKey): DiscoveredItem[] {
  if (sort === "default") return items;
  const sorted = [...items];
  if (sort === "name") {
    return sorted.sort((a, b) => a.title.localeCompare(b.title));
  }
  const dir = sort === "price-asc" ? 1 : -1;
  return sorted.sort((a, b) => {
    const pa = a.price === null ? null : Number(a.price);
    const pb = b.price === null ? null : Number(b.price);
    if (pa === null || pb === null) {
      if (pa === pb) return 0;
      return pa === null ? 1 : -1; // nulls last in both directions
    }
    return (pa - pb) * dir;
  });
}

export interface SelectionContext {
  /** Keys that became watched during this session (after a partial add). */
  watched: ReadonlySet<string>;
  variantChoice: Readonly<Record<string, string>>;
}

export function isWatching(item: DiscoveredItem, ctx: SelectionContext): boolean {
  return item.watching || ctx.watched.has(item.key);
}

/** Selectable = not watched, and variant products need a chosen option. */
export function isSelectable(item: DiscoveredItem, ctx: SelectionContext): boolean {
  if (isWatching(item, ctx)) return false;
  return !hasVariants(item) || ctx.variantChoice[item.key] !== undefined;
}

export type SelectAllState = "none" | "some" | "all";

export function selectAllState(
  visible: DiscoveredItem[],
  selected: ReadonlySet<string>,
  ctx: SelectionContext,
): SelectAllState {
  const keys = visible.filter((i) => isSelectable(i, ctx)).map((i) => i.key);
  const count = keys.filter((k) => selected.has(k)).length;
  if (count === 0) return "none";
  return count === keys.length ? "all" : "some";
}

/** Select all (or clear) the visible selectable items; other selections are kept. */
export function applySelectAll(
  visible: DiscoveredItem[],
  selected: ReadonlySet<string>,
  ctx: SelectionContext,
  state: SelectAllState,
): Set<string> {
  const next = new Set(selected);
  for (const item of visible) {
    if (!isSelectable(item, ctx)) continue;
    if (state === "all") next.delete(item.key);
    else next.add(item.key);
  }
  return next;
}

/** Request body items, in grid order, for the selected keys. */
export function buildAddItems(
  items: DiscoveredItem[],
  selected: ReadonlySet<string>,
  variantChoice: Readonly<Record<string, string>>,
): DiscoveryAddItem[] {
  return items
    .filter((i) => selected.has(i.key))
    .map((i) =>
      hasVariants(i) ? { key: i.key, variant_id: variantChoice[i.key] } : { key: i.key },
    );
}
