import { Link } from "react-router";
import type { WatchSummary } from "@/api/queries/watches";
import { formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ProductImage } from "@/components/products/ProductImage";
import { PriceDisplay } from "./PriceDisplay";
import { StatusBadges } from "./StatusBadges";
import { ScrapeStatusBadge } from "./ScrapeStatusBadge";
import { PickVariantLink } from "./PickVariantLink";
import { StockBadge } from "./StockBadge";
import { WatchRowMenu } from "./WatchRowMenu";
import { Sparkline } from "@/components/charts/Sparkline";
import { useElementWidth } from "@/lib/useElementWidth";
import { PctChange } from "./TrendCell";

export function WatchCard({ watch: w }: { watch: WatchSummary }) {
  const [sparkRef, sparkWidth] = useElementWidth<HTMLDivElement>();
  return (
    <li
      data-paused={!w.active || undefined}
      className={cn(
        "space-y-3 rounded-lg border bg-card p-3 text-card-foreground",
        !w.active && "text-muted-foreground opacity-60",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-center gap-3">
          <ProductImage src={w.product.image_url} alt="" size="md" />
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
              className="text-xs text-muted-foreground hover:text-foreground hover:underline"
            >
              {w.retailer.name}
            </a>
          </div>
        </div>
        <WatchRowMenu watch={w} />
      </div>
      <div className="flex items-baseline justify-between gap-2">
        <div className="flex flex-col">
          <PriceDisplay
            price={w.product.current_price}
            currency={w.product.currency}
            target={w.target_price}
            className="text-lg font-semibold"
          />
          {w.product.current_price === null && !w.last_scraped_at && (
            <span className="text-xs text-muted-foreground">Checking price…</span>
          )}
        </div>
        <span className="tabular text-xs text-muted-foreground">
          Target {formatMoney(w.target_price, w.product.currency)}
        </span>
      </div>
      <div className="flex items-center justify-between gap-2">
        <div ref={sparkRef} className="min-w-0 flex-1">
          <Sparkline
            points={w.trend.points}
            pctChange={w.trend.pct_change}
            width={sparkWidth ?? 200}
            height={32}
          />
        </div>
        <PctChange pct={w.trend.pct_change} />
      </div>
      <div className="flex flex-wrap items-center gap-1">
        <StockBadge inStock={w.product.in_stock} lastScrapedAt={w.last_scraped_at} />
        <ScrapeStatusBadge
          status={w.product.scrape_status}
          error={w.product.scrape_error}
          code={w.product.scrape_error_code}
        />
        <PickVariantLink watch={w} />
        <StatusBadges watch={w} hideEmpty />
      </div>
    </li>
  );
}
