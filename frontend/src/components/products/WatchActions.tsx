import { Eye, Pencil, Shapes } from "lucide-react";
import type { Watch } from "@/api/queries/watches";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMoney, type Currency } from "@/lib/format";

/** Watch state labels: Watching/Paused first, then target and restock alerts. */
export function WatchBadges({
  watch,
  currency = "USD",
}: {
  watch: Watch | null | undefined;
  currency?: Currency;
}) {
  if (!watch) return null;
  return (
    <>
      <Badge variant={watch.active ? "default" : "secondary"}>
        {watch.active ? "Watching" : "Paused"}
      </Badge>
      {watch.target_price && (
        <Badge variant="outline">
          Target {formatMoney(watch.target_price, currency)}
        </Badge>
      )}
      {watch.notify_on_restock && <Badge variant="outline">Restock alerts</Badge>}
    </>
  );
}

export function WatchActions({
  watch,
  onEdit,
  onCreate,
  onChangeVariant,
  variantRequired = false,
}: {
  watch: Watch | null | undefined;
  onEdit: () => void;
  onCreate: () => void;
  /** Shown only for watched products that support variants (SPEC 20.2). */
  onChangeVariant?: () => void;
  /** The product's scrape failed with `variant_required`: make the picker the primary action. */
  variantRequired?: boolean;
}) {
  if (watch === undefined)
    return <Skeleton className="h-9 w-40" data-testid="watch-actions-loading" />;

  if (watch === null) {
    return (
      <Button onClick={onCreate}>
        <Eye aria-hidden="true" />
        Watch this product
      </Button>
    );
  }

  return (
    <>
      {onChangeVariant && (
        <Button
          variant={variantRequired ? "default" : "outline"}
          size="sm"
          onClick={onChangeVariant}
        >
          <Shapes aria-hidden="true" />
          {variantRequired ? "Pick a variant" : "Change variant"}
        </Button>
      )}
      <Button variant="outline" size="sm" onClick={onEdit}>
        <Pencil aria-hidden="true" />
        Edit watch
      </Button>
    </>
  );
}
