import type { ReactNode } from "react";
import { ExternalLink } from "lucide-react";
import type { Product } from "@/api/queries/products";
import { ScrapeStatusBadge } from "@/components/watches/ScrapeStatusBadge";
import { StockBadge } from "@/components/watches/StockBadge";
import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatDateTime, formatMoney, formatRelativeTime } from "@/lib/format";

export function ProductHeader({
  product,
  isAllTimeLow,
  actions,
}: {
  product: Product;
  isAllTimeLow?: boolean | null;
  actions?: ReactNode;
}) {
  const retailer = product.retailer.name;
  return (
    <header className="flex flex-col gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight">{product.title}</h1>
        <p className="mt-1 flex items-center gap-1.5 text-sm text-muted-foreground">
          <span>
            {retailer} · {product.retailer.domain}
          </span>
          <a
            href={product.url}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={`Open on ${retailer}`}
            className="inline-flex rounded-sm p-0.5 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <ExternalLink className="h-4 w-4" aria-hidden="true" />
          </a>
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <span className="tabular text-3xl font-semibold" data-testid="current-price">
          {formatMoney(product.current_price)}
        </span>
        <StockBadge inStock={product.in_stock} lastScrapedAt={product.last_scraped_at} />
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
          <span className="text-sm text-muted-foreground">Not checked yet</span>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
