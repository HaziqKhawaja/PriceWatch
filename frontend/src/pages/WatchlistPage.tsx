import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { Plus } from "lucide-react";
import { useWatchSummary } from "@/api/queries/watches";
import { AlertStrip } from "@/components/notifications/AlertStrip";
import { useAddProductDialog } from "@/components/products/add-product-context";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  sortWatches,
  type SortKey,
  type SortState,
} from "@/components/watches/sortWatches";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { WatchCard } from "@/components/watches/WatchCard";
import { WatchTable } from "@/components/watches/WatchTable";

const LIMIT = 50;

export function WatchlistPage() {
  useDocumentTitle("Watchlist");
  const { open } = useAddProductDialog();
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number.parseInt(params.get("page") ?? "1", 10) || 1);
  const offset = (page - 1) * LIMIT;
  const { data, isPending, isError, error, refetch, isFetching } = useWatchSummary({
    days: 30,
    limit: LIMIT,
    offset,
  });
  const [sort, setSort] = useState<SortState | null>(null);

  const items = useMemo(() => sortWatches(data?.items ?? [], sort), [data, sort]);

  const onSort = (key: SortKey) =>
    setSort((s) =>
      s?.key === key
        ? { key, dir: s.dir === "asc" ? "desc" : "asc" }
        : { key, dir: "asc" },
    );

  const goToPage = (p: number) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (p <= 1) next.delete("page");
        else next.set("page", String(p));
        return next;
      },
      { replace: false },
    );

  const total = data?.total ?? 0;
  const loadedTotal = data?.total;

  // Deleting the last row of the last page leaves the URL past the end: step back.
  useEffect(() => {
    if (loadedTotal === undefined || page <= 1 || offset < loadedTotal) return;
    const lastPage = Math.max(1, Math.ceil(loadedTotal / LIMIT));
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (lastPage <= 1) next.delete("page");
        else next.set("page", String(lastPage));
        return next;
      },
      { replace: true },
    );
  }, [loadedTotal, page, offset, setParams]);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-baseline gap-2">
          <h1 className="text-2xl font-semibold tracking-tight">Watchlist</h1>
          {data && <span className="tabular text-sm text-muted-foreground">{total}</span>}
        </div>
        <Button onClick={open}>
          <Plus aria-hidden="true" />
          Add product
        </Button>
      </div>

      <AlertStrip />

      {isPending ? (
        <div className="space-y-2" data-testid="watchlist-loading" aria-busy="true">
          {Array.from({ length: 5 }, (_, i) => (
            <Skeleton key={i} className="h-14 w-full" />
          ))}
        </div>
      ) : isError ? (
        <Card role="alert">
          <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
            <div>
              <p className="font-medium">Couldn&apos;t load your watchlist</p>
              <p className="text-sm text-muted-foreground">{error.message}</p>
            </div>
            <Button
              variant="outline"
              onClick={() => void refetch()}
              disabled={isFetching}
            >
              Retry
            </Button>
          </CardContent>
        </Card>
      ) : total === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-start gap-4 p-6">
            <p className="text-sm text-muted-foreground">
              You&apos;re not watching anything yet. Paste a product URL to start tracking
              its price.
            </p>
            <Button onClick={open}>
              <Plus aria-hidden="true" />
              Add product
            </Button>
          </CardContent>
        </Card>
      ) : (
        <>
          <WatchTable items={items} sort={sort} onSort={onSort} />
          <ul className="space-y-2 md:hidden" aria-label="Watchlist">
            {items.map((w) => (
              <WatchCard key={w.id} watch={w} />
            ))}
          </ul>
          {total > LIMIT && (
            <nav
              aria-label="Pagination"
              className="flex items-center justify-between gap-2 text-sm"
            >
              <span className="tabular text-muted-foreground">
                Showing {offset + 1}–{Math.min(offset + LIMIT, total)} of {total}
              </span>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => goToPage(page - 1)}
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={offset + LIMIT >= total}
                  onClick={() => goToPage(page + 1)}
                >
                  Next
                </Button>
              </div>
            </nav>
          )}
        </>
      )}
    </div>
  );
}
