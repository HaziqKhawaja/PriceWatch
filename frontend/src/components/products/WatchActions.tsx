import { Eye, Pencil } from "lucide-react";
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
}: {
  watch: Watch | null | undefined;
  onEdit: () => void;
  onCreate: () => void;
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
    <Button variant="outline" size="sm" onClick={onEdit}>
      <Pencil aria-hidden="true" />
      Edit watch
    </Button>
  );
}
