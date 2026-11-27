import { Eye, Loader2, Pencil } from "lucide-react";
import { toast } from "sonner";
import { useCreateWatch, type Watch } from "@/api/queries/watches";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMoney } from "@/lib/format";

export function WatchActions({
  productId,
  watch,
  onEdit,
}: {
  productId: number;
  watch: Watch | null | undefined;
  onEdit?: () => void;
}) {
  const create = useCreateWatch();

  if (watch === undefined)
    return <Skeleton className="h-9 w-40" data-testid="watch-actions-loading" />;

  if (watch === null) {
    const onClick = () =>
      create.mutate(
        { product_id: productId, notify_on_restock: false },
        {
          onSuccess: () => toast.success("Now watching this product"),
          onError: (e) =>
            e.status === 409
              ? toast.error("You're already watching this product")
              : toast.error(e.message),
        },
      );
    return (
      <Button onClick={onClick} disabled={create.isPending}>
        {create.isPending ? (
          <Loader2 className="animate-spin" aria-hidden="true" />
        ) : (
          <Eye aria-hidden="true" />
        )}
        Watch this product
      </Button>
    );
  }

  return (
    <>
      <Badge variant={watch.active ? "default" : "secondary"}>
        {watch.active ? "Watching" : "Paused"}
      </Badge>
      {watch.target_price && (
        <Badge variant="outline">Target {formatMoney(watch.target_price)}</Badge>
      )}
      {watch.notify_on_restock && <Badge variant="outline">Restock alerts</Badge>}
      {onEdit && (
        <Button variant="outline" size="sm" onClick={onEdit}>
          <Pencil aria-hidden="true" />
          Edit watch
        </Button>
      )}
    </>
  );
}
