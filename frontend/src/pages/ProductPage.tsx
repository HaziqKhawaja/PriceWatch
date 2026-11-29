import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useProduct, useTrends } from "@/api/queries/products";
import { findWatchForProduct, useAllWatches } from "@/api/queries/watches";
import { PriceChart, PriceChartSkeleton } from "@/components/charts/PriceChart";
import { CsvDownloadMenu } from "@/components/products/CsvDownloadMenu";
import { ProductHeader } from "@/components/products/ProductHeader";
import { RangeTabs } from "@/components/products/RangeTabs";
import { RecentScrapes } from "@/components/products/RecentScrapes";
import { StatsCards } from "@/components/products/StatsCards";
import { WatchActions, WatchBadges } from "@/components/products/WatchActions";
import { ChangeVariantSheet } from "@/components/variants/ChangeVariantSheet";
import { EditWatchSheet } from "@/components/watches/EditWatchSheet";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import {
  DEFAULT_RANGE,
  parseRange,
  rangeDays,
  rangeHours,
  type RangeKey,
} from "@/lib/ranges";

function ErrorCard({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <Card role="alert">
      <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
        <div>
          <p className="font-medium">Couldn&apos;t load this section</p>
          <p className="text-sm text-muted-foreground">{message}</p>
        </div>
        <Button variant="outline" onClick={onRetry}>
          Retry
        </Button>
      </CardContent>
    </Card>
  );
}

export function ProductPage() {
  const { productId: rawId } = useParams();
  const productId = Number(rawId);
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const [sheetOpen, setSheetOpen] = useState(false);
  const [variantOpen, setVariantOpen] = useState(false);
  const range = parseRange(params.get("range"));

  const product = useProduct(productId);
  const trends = useTrends(productId, rangeDays(range), rangeHours(range));
  const watches = useAllWatches();
  const watch = findWatchForProduct(watches.data, productId);

  const notFound =
    !Number.isInteger(productId) || productId <= 0 || product.error?.status === 404;
  useDocumentTitle(notFound ? "Product not found" : (product.data?.title ?? "Product"));

  const setRange = (key: RangeKey) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (key === DEFAULT_RANGE) next.delete("range");
        else next.set("range", key);
        return next;
      },
      { replace: true },
    );

  if (notFound) {
    return (
      <Card>
        <CardContent className="flex flex-col items-start gap-3 p-6">
          <h1 className="text-xl font-semibold">Product not found</h1>
          <p className="text-sm text-muted-foreground">
            This product doesn&apos;t exist or is no longer tracked.
          </p>
          <Button asChild variant="outline">
            <Link to="/">
              <ArrowLeft aria-hidden="true" />
              Back to watchlist
            </Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  const targetPrice =
    watch?.target_price !== undefined && watch?.target_price !== null
      ? Number(watch.target_price)
      : null;

  return (
    <div className="space-y-6">
      {product.isPending ? (
        <div className="space-y-3" aria-busy="true" data-testid="product-loading">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-4 w-1/3" />
          <Skeleton className="h-10 w-40" />
        </div>
      ) : product.isError ? (
        <ErrorCard
          message={product.error.message}
          onRetry={() => void product.refetch()}
        />
      ) : (
        <ProductHeader
          product={product.data}
          targetPrice={watch?.target_price ?? null}
          isAllTimeLow={trends.data?.stats.is_all_time_low ?? null}
          labels={
            watch ? <WatchBadges watch={watch} currency={product.data.currency} /> : null
          }
          actions={
            <>
              <WatchActions
                watch={watch}
                onEdit={() => setSheetOpen(true)}
                onCreate={() => setSheetOpen(true)}
                onChangeVariant={
                  product.data.supports_variants ? () => setVariantOpen(true) : undefined
                }
                variantRequired={product.data.scrape_error_code === "variant_required"}
              />
              <CsvDownloadMenu productId={productId} rangeKey={range} />
            </>
          }
        />
      )}

      <section aria-labelledby="price-history-heading" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="price-history-heading" className="text-lg font-medium">
            Price history
          </h2>
          <RangeTabs value={range} onChange={setRange} />
        </div>
        {trends.isPending ? (
          <PriceChartSkeleton />
        ) : trends.isError ? (
          <ErrorCard
            message={trends.error.message}
            onRetry={() => void trends.refetch()}
          />
        ) : (
          <PriceChart
            series={trends.data.series}
            targetPrice={targetPrice}
            rangeKey={range}
            currency={trends.data.currency}
          />
        )}
        <StatsCards
          stats={trends.data?.stats}
          loading={trends.isPending}
          currency={trends.data?.currency}
        />
      </section>

      <RecentScrapes productId={productId} currency={product.data?.currency} />

      {product.data && watch !== undefined && (
        <EditWatchSheet
          open={sheetOpen}
          onOpenChange={setSheetOpen}
          productTitle={product.data.title}
          productId={productId}
          currency={product.data.currency}
          stockUnknown={
            product.data.in_stock === null && Boolean(product.data.last_scraped_at)
          }
          watch={watch}
          onDeleted={() => navigate("/")}
        />
      )}

      {product.data && watch && product.data.supports_variants && (
        <ChangeVariantSheet
          open={variantOpen}
          onOpenChange={setVariantOpen}
          watchId={watch.id}
          productId={productId}
          productTitle={product.data.title}
          productImage={product.data.image_url}
          onChanged={(moved) => navigate(`/products/${moved.id}`, { replace: true })}
        />
      )}
    </div>
  );
}
