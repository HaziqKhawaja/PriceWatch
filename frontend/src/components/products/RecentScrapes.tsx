import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import { useHistory } from "@/api/queries/products";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { StockBadge } from "@/components/watches/StockBadge";
import {
  formatDateTime,
  formatMoney,
  formatRelativeTime,
  type Currency,
} from "@/lib/format";
import { cn } from "@/lib/utils";

export function RecentScrapes({
  productId,
  currency = "USD",
}: {
  productId: number;
  currency?: Currency;
}) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const history = useHistory(productId, { enabled: open });
  const items = history.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <section>
      <Button
        variant="ghost"
        className="-ml-3"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
      >
        <ChevronDown
          className={cn("transition-transform", open && "rotate-180")}
          aria-hidden="true"
        />
        Recent scrapes
      </Button>
      <div id={panelId} hidden={!open} className="mt-2">
        {open && (
          <>
            {history.isError ? (
              <div role="alert" className="flex items-center gap-3 text-sm">
                <span>Couldn't load recent scrapes.</span>
                <Button size="sm" variant="outline" onClick={() => history.refetch()}>
                  Retry
                </Button>
              </div>
            ) : history.isPending ? (
              <div className="space-y-2" data-testid="scrapes-loading">
                {[0, 1, 2].map((i) => (
                  <Skeleton key={i} className="h-8 w-full" />
                ))}
              </div>
            ) : items.length === 0 ? (
              <p className="text-sm text-muted-foreground">No scrapes recorded yet.</p>
            ) : (
              <>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Time</TableHead>
                      <TableHead className="text-right">Price</TableHead>
                      <TableHead>Stock</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {items.map((s) => (
                      <TableRow key={s.scraped_at}>
                        <TableCell>
                          {formatDateTime(s.scraped_at)}{" "}
                          <span className="text-muted-foreground">
                            ({formatRelativeTime(s.scraped_at)})
                          </span>
                        </TableCell>
                        <TableCell className="tabular text-right">
                          {formatMoney(s.price, currency)}
                        </TableCell>
                        <TableCell>
                          {s.in_stock === null ? (
                            <span className="text-muted-foreground">Unknown</span>
                          ) : (
                            <StockBadge inStock={s.in_stock} />
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                {history.hasNextPage && (
                  <Button
                    variant="outline"
                    size="sm"
                    className="mt-3"
                    disabled={history.isFetchingNextPage}
                    onClick={() => history.fetchNextPage()}
                  >
                    {history.isFetchingNextPage ? "Loading…" : "Load more"}
                  </Button>
                )}
              </>
            )}
          </>
        )}
      </div>
    </section>
  );
}
