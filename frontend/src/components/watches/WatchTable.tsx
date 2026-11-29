import { Link } from "react-router";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import type { WatchSummary } from "@/api/queries/watches";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatMoney } from "@/lib/format";
import { ProductImage } from "@/components/products/ProductImage";
import { PriceDisplay } from "./PriceDisplay";
import { cn } from "@/lib/utils";
import { ScrapeStatusBadge } from "./ScrapeStatusBadge";
import { PickVariantLink } from "./PickVariantLink";
import { StockBadge } from "./StockBadge";
import type { SortKey, SortState } from "./sortWatches";
import { TrendCell } from "./TrendCell";
import { WatchRowMenu } from "./WatchRowMenu";

interface Props {
  items: WatchSummary[];
  sort: SortState | null;
  onSort: (key: SortKey) => void;
}

function SortHead({
  label,
  sortKey,
  sort,
  onSort,
  className,
}: {
  label: string;
  sortKey: SortKey;
  sort: SortState | null;
  onSort: (key: SortKey) => void;
  className?: string;
}) {
  const active = sort?.key === sortKey;
  const Icon = !active ? ArrowUpDown : sort.dir === "asc" ? ArrowUp : ArrowDown;
  return (
    <TableHead
      className={className}
      aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}
    >
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className="-ml-1 inline-flex items-center gap-1 rounded px-1 py-0.5 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {label}
        <Icon className={cn("h-3 w-3", !active && "opacity-50")} aria-hidden="true" />
      </button>
    </TableHead>
  );
}

export function WatchTable({ items, sort, onSort }: Props) {
  return (
    <div className="hidden overflow-x-auto rounded-lg border md:block">
      <Table>
        <TableHeader>
          <TableRow>
            <SortHead label="Product" sortKey="product" sort={sort} onSort={onSort} />
            <SortHead
              label="Price"
              sortKey="price"
              sort={sort}
              onSort={onSort}
              className="text-right"
            />
            <TableHead className="text-right">Target</TableHead>
            <SortHead label="30d" sortKey="change" sort={sort} onSort={onSort} />
            <TableHead>Stock</TableHead>
            <TableHead className="w-10">
              <span className="sr-only">Actions</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((w) => (
            <TableRow
              key={w.id}
              data-paused={!w.active || undefined}
              className={cn(
                !w.active && "text-muted-foreground [&>td:not(:last-child)]:opacity-50",
              )}
            >
              <TableCell className="max-w-[18rem]">
                <div className="flex items-center gap-3">
                  <ProductImage src={w.product.image_url} alt="" size="sm" />
                  <div className="min-w-0">
                    <Link
                      to={`/products/${w.product_id}`}
                      className="block truncate font-medium text-foreground hover:underline"
                    >
                      {w.product.title}
                    </Link>
                    <a
                      href={w.product.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="block truncate text-xs text-muted-foreground hover:text-foreground hover:underline"
                    >
                      {w.retailer.name}
                    </a>
                  </div>
                </div>
              </TableCell>
              <TableCell className="whitespace-nowrap text-right">
                <PriceDisplay
                  price={w.product.current_price}
                  currency={w.product.currency}
                  target={w.target_price}
                />
                {w.product.current_price === null && !w.last_scraped_at && (
                  <div className="text-xs text-muted-foreground">Checking price…</div>
                )}
              </TableCell>
              <TableCell className="tabular text-right text-muted-foreground">
                {formatMoney(w.target_price, w.product.currency)}
              </TableCell>
              <TableCell>
                <TrendCell watch={w} />
              </TableCell>
              <TableCell>
                <div className="flex flex-col items-start gap-1">
                  <StockBadge
                    inStock={w.product.in_stock}
                    lastScrapedAt={w.last_scraped_at}
                  />
                  <ScrapeStatusBadge
                    status={w.product.scrape_status}
                    error={w.product.scrape_error}
                    code={w.product.scrape_error_code}
                  />
                  <PickVariantLink watch={w} />
                </div>
              </TableCell>
              <TableCell>
                <WatchRowMenu watch={w} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
