import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Loader2 } from "lucide-react";
import { toast } from "sonner";
import {
  useDiscoveryAdd,
  type DiscoveredItem,
  type DiscoveryRead,
} from "@/api/queries/discovery";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  applySelectAll,
  buildAddItems,
  filterItems,
  isSelectable,
  isWatching,
  selectAllState,
  SORT_OPTIONS,
  sortItems,
  type SelectionContext,
  type SortKey,
} from "./discoveryState";
import { DiscoveryCard } from "./DiscoveryCard";

interface Props {
  discovery: DiscoveryRead;
  onBack: () => void;
  onClose: () => void;
  /** Re-run /discover for the same URL (after the server cache expired). */
  onBrowseAgain: () => void;
}

const selectClass =
  "h-10 rounded-md border border-input bg-background px-3 text-sm ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2";

export function DiscoveryGrid({ discovery, onBack, onClose, onBrowseAgain }: Props) {
  const { items } = discovery;
  const add = useDiscoveryAdd();
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState<SortKey>("default");
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [variantChoice, setVariantChoice] = useState<Record<string, string>>({});
  const [watched, setWatched] = useState<ReadonlyMap<string, number | null>>(new Map());
  const [failures, setFailures] = useState<Record<string, string>>({});
  const [banner, setBanner] = useState<{ message: string; expired: boolean } | null>(
    null,
  );
  const selectAllRef = useRef<HTMLInputElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const adding = add.isPending;

  const ctx: SelectionContext = useMemo(
    () => ({ watched: new Set(watched.keys()), variantChoice }),
    [watched, variantChoice],
  );
  const visible = useMemo(
    () => sortItems(filterItems(items, filter), sort),
    [items, filter, sort],
  );
  const allState = selectAllState(visible, selected, ctx);
  const selectableVisible = visible.filter((i) => isSelectable(i, ctx)).length;

  useEffect(() => {
    if (selectAllRef.current) selectAllRef.current.indeterminate = allState === "some";
  }, [allState]);

  // The grid is inert while the add request runs.
  useEffect(() => {
    bodyRef.current?.toggleAttribute("inert", adding);
  }, [adding]);

  const toggle = (key: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  const changeVariant = (key: string, variantId: string) => {
    setVariantChoice((prev) => {
      const next = { ...prev };
      if (variantId) next[key] = variantId;
      else delete next[key];
      return next;
    });
    setSelected((prev) => {
      const next = new Set(prev);
      if (variantId) next.add(key);
      else next.delete(key);
      return next;
    });
  };

  const submit = async () => {
    const requestItems = buildAddItems(items, selected, variantChoice);
    if (requestItems.length === 0) return;
    setBanner(null);
    let result;
    try {
      result = await add.mutateAsync({
        discoveryId: discovery.discovery_id,
        items: requestItems,
      });
    } catch (e) {
      const err = e as { status?: number; message?: string };
      setBanner(
        err.status === 404
          ? { message: "These results have expired.", expired: true }
          : { message: err.message ?? "Couldn't add those products.", expired: false },
      );
      return;
    }
    const failedByKey = Object.fromEntries(result.failed.map((f) => [f.key, f.message]));
    const succeeded = requestItems.filter((i) => !(i.key in failedByKey));
    const unpriced = succeeded.filter(
      (i) => items.find((it) => it.key === i.key)?.price === null,
    ).length;
    const pricesNote =
      unpriced > 0
        ? [
            {
              description: `Prices for ${unpriced} ${unpriced === 1 ? "product" : "products"} will appear in a few minutes.`,
            },
          ]
        : [];
    if (result.failed.length === 0) {
      const n = succeeded.length;
      toast.success(
        `Now watching ${n} ${n === 1 ? "product" : "products"}`,
        ...pricesNote,
      );
      onClose();
      return;
    }
    setWatched((prev) => {
      const next = new Map(prev);
      for (const { key } of succeeded) {
        next.set(key, result.product_ids[key] ?? null);
      }
      return next;
    });
    setFailures(failedByKey);
    setSelected(new Set(result.failed.map((f) => f.key)));
    toast.success(
      `Added ${succeeded.length}, ${result.failed.length} couldn't be added`,
      ...pricesNote,
    );
  };

  const watchingProductId = (item: DiscoveredItem) =>
    item.watching ? item.product_id : (watched.get(item.key) ?? null);

  const domain = discovery.domain;
  const found =
    discovery.truncated && discovery.total_found > items.length
      ? ` (Showing ${items.length} of ${discovery.total_found} found)`
      : "";

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-medium">
            {items.length} {items.length === 1 ? "product" : "products"} from {domain}
            {found && <span className="font-normal text-muted-foreground">{found}</span>}
          </p>
          <Button
            type="button"
            variant="link"
            size="sm"
            onClick={onBack}
            disabled={adding}
          >
            <ArrowLeft aria-hidden="true" />
            Different page
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Input
            type="search"
            aria-label="Filter products by name"
            placeholder="Filter by name"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            className="w-full sm:w-64"
          />
          <select
            aria-label="Sort products"
            value={sort}
            onChange={(e) => setSort(e.target.value as SortKey)}
            className={selectClass}
          >
            {SORT_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-2 text-sm">
            <input
              ref={selectAllRef}
              type="checkbox"
              className="h-4 w-4 accent-primary"
              checked={allState === "all"}
              disabled={selectableVisible === 0 || adding}
              onChange={() =>
                setSelected(applySelectAll(visible, selected, ctx, allState))
              }
            />
            Select all
          </label>
        </div>
        {banner && (
          <Alert variant="destructive">
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>{banner.message}</span>
              {banner.expired && (
                <Button type="button" variant="outline" size="sm" onClick={onBrowseAgain}>
                  Browse again
                </Button>
              )}
            </AlertDescription>
          </Alert>
        )}
      </div>
      <div
        ref={bodyRef}
        aria-busy={adding}
        className="min-h-0 flex-1 overflow-y-auto"
        data-testid="discovery-body"
      >
        {visible.length === 0 ? (
          <p className="py-10 text-center text-sm text-muted-foreground">
            No products match &ldquo;{filter}&rdquo;.
          </p>
        ) : (
          <div
            className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3"
            data-testid="discovery-grid"
          >
            {visible.map((item) => (
              <DiscoveryCard
                key={item.key}
                item={item}
                selected={selected.has(item.key)}
                variantId={variantChoice[item.key]}
                watching={isWatching(item, ctx)}
                productId={watchingProductId(item)}
                failure={failures[item.key]}
                onToggle={toggle}
                onVariantChange={changeVariant}
                onNavigate={onClose}
              />
            ))}
          </div>
        )}
      </div>
      <div className="flex items-center justify-between gap-3 border-t pt-3">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {selected.size} selected
        </p>
        <div className="flex gap-2">
          <Button type="button" variant="outline" onClick={onClose} disabled={adding}>
            Cancel
          </Button>
          <Button
            type="button"
            disabled={selected.size === 0 || adding}
            onClick={() => void submit()}
          >
            {adding && <Loader2 className="animate-spin" aria-hidden="true" />}
            {adding ? "Adding…" : `Add ${selected.size} to watchlist`}
          </Button>
        </div>
      </div>
    </div>
  );
}
