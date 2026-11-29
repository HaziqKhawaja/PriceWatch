import type { ReactNode } from "react";
import type { Product } from "@/api/queries/products";
import { PriceDisplay } from "@/components/watches/PriceDisplay";
import { ScrapeStatusBadge } from "@/components/watches/ScrapeStatusBadge";
import { StockBadge } from "@/components/watches/StockBadge";
import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatDateTime, formatRelativeTime } from "@/lib/format";
import { ProductImage } from "./ProductImage";
import { NextUpdateCountdown } from "./NextUpdateCountdown";

export function ProductHeader({
  product,
  targetPrice,
  isAllTimeLow,
  labels,
  actions,
}: {
  product: Product;
  targetPrice?: string | number | null;
  isAllTimeLow?: boolean | null;
  /** Leftmost labels on the row below the price (e.g. Watching/Paused). */
  labels?: ReactNode;
  actions?: ReactNode;
}) {
  const retailer = product.retailer.name;
  const showLabels =
    Boolean(labels) ||
    Boolean(isAllTimeLow) ||
    (product.scrape_status && product.scrape_status !== "ok");
  return (
    <header className="flex flex-col gap-4">
      <div className="flex items-center gap-4">
        <ProductImage src={product.image_url} alt="" size="lg" fit="contain" />
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight">{product.title}</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            <a
              href={product.url}
              target="_blank"
              rel="noopener noreferrer"
              title={`Open on ${retailer}`}
              className="rounded-sm underline-offset-4 hover:text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {retailer}
            </a>
          </p>
        </div>
      </div>
      {/* Price row: price, stock and last checked; next-update countdown pinned right. */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <PriceDisplay
          price={product.current_price}
          currency={product.currency}
          target={targetPrice}
          className="text-3xl font-semibold"
          testId="current-price"
        />
        <StockBadge inStock={product.in_stock} lastScrapedAt={product.last_scraped_at} />
        {product.last_scraped_at ? (
          <Tooltip>
            <TooltipTrigger asChild>
              <span tabIndex={0} className="text-sm text-muted-foreground">
                Last checked {formatRelativeTime(product.last_scraped_at)}
              </span>
            </TooltipTrigger>
            <TooltipContent>{formatDateTime(product.last_scraped_at)}</TooltipContent>
          </Tooltip>
        ) : (
          <span className="text-sm text-muted-foreground">
            {product.current_price === null ? "Checking price…" : "Not checked yet"}
          </span>
        )}
        <NextUpdateCountdown nextScrapeAt={product.next_scrape_at} className="ml-auto" />
      </div>
      {(showLabels || actions) && (
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap items-center gap-2">
            {labels}
            <ScrapeStatusBadge
              status={product.scrape_status}
              error={product.scrape_error}
              code={product.scrape_error_code}
            />
            {isAllTimeLow && (
              <Badge className="bg-price-down text-background hover:bg-price-down">
                All-time low
              </Badge>
            )}
          </div>
          {actions && (
            <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
              {actions}
            </div>
          )}
        </div>
      )}
    </header>
  );
}
