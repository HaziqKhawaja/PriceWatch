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
import { cn } from "@/lib/utils";
import { StatusBadges } from "./StatusBadges";
import { ScrapeStatusBadge } from "./ScrapeStatusBadge";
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
            <SortHead label="Status" sortKey="status" sort={sort} onSort={onSort} />
            <TableHead className="w-10">
              <span className="sr-only">Actions</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((w) => (
            <TableRow key={w.id} className={cn(!w.active && "text-muted-foreground")}>
              <TableCell className="max-w-[18rem]">
                <Link
                  to={`/products/${w.product_id}`}
                  className="block truncate font-medium text-foreground hover:underline"
                >
                  {w.product.title}
                </Link>
                <div className="truncate text-xs text-muted-foreground">
                  {w.retailer.name}
                </div>
              </TableCell>
              <TableCell className="tabular text-right">
                {formatMoney(w.product.current_price)}
              </TableCell>
              <TableCell className="tabular text-right text-muted-foreground">
                {formatMoney(w.target_price)}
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
                </div>
              </TableCell>
              <TableCell>
                <StatusBadges watch={w} />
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
