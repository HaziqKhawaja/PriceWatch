import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

export const STOCK_UNKNOWN_TOOLTIP = "This store doesn't publish stock data";

/**
 * `lastScrapedAt` distinguishes "never scraped yet" (plain "Unknown") from "scraped, but the
 * store publishes no stock data" ("Stock unknown" with an explanatory tooltip).
 */
export function StockBadge({
  inStock,
  lastScrapedAt = null,
}: {
  inStock: boolean | null;
  lastScrapedAt?: string | null;
}) {
  if (inStock === null) {
    if (!lastScrapedAt)
      return (
        <Badge variant="outline" className="whitespace-nowrap text-muted-foreground">
          Unknown
        </Badge>
      );
    return (
      <Tooltip>
        <TooltipTrigger asChild>
          <Badge
            variant="outline"
            tabIndex={0}
            className="whitespace-nowrap text-muted-foreground"
          >
            Stock unknown
          </Badge>
        </TooltipTrigger>
        <TooltipContent>{STOCK_UNKNOWN_TOOLTIP}</TooltipContent>
      </Tooltip>
    );
  }
  return inStock ? (
    <Badge variant="secondary" className="whitespace-nowrap">
      In stock
    </Badge>
  ) : (
    <Badge variant="outline" className="whitespace-nowrap">
      Out of stock
    </Badge>
  );
}
