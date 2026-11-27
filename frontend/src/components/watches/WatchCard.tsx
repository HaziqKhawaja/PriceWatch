import { Link } from "react-router";
import type { WatchSummary } from "@/api/queries/watches";
import { formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";
import { StatusBadges } from "./StatusBadges";
import { ScrapeStatusBadge } from "./ScrapeStatusBadge";
import { StockBadge } from "./StockBadge";
import { WatchRowMenu } from "./WatchRowMenu";
import { Sparkline } from "@/components/charts/Sparkline";
import { useElementWidth } from "@/lib/useElementWidth";
import { PctChange } from "./TrendCell";

export function WatchCard({ watch: w }: { watch: WatchSummary }) {
  const [sparkRef, sparkWidth] = useElementWidth<HTMLDivElement>();
  return (
    <li
      className={cn(
        "space-y-3 rounded-lg border bg-card p-3 text-card-foreground",
        !w.active && "text-muted-foreground",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <Link
            to={`/products/${w.product_id}`}
            className="block truncate font-medium text-foreground hover:underline"
          >
            {w.product.title}
          </Link>
          <div className="text-xs text-muted-foreground">{w.retailer.name}</div>
        </div>
        <WatchRowMenu watch={w} />
      </div>
      <div className="flex items-baseline justify-between gap-2">
        <span className="tabular text-lg font-semibold text-foreground">
          {formatMoney(w.product.current_price)}
        </span>
        <span className="tabular text-xs text-muted-foreground">
          Target {formatMoney(w.target_price)}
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
        <StatusBadges watch={w} hideEmpty />
      </div>
    </li>
  );
}
