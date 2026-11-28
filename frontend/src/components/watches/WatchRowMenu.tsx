import { useState } from "react";
import { Link } from "react-router";
import { MoreHorizontal } from "lucide-react";
import { toast } from "sonner";
import { useDeleteWatch, useUpdateWatch, type WatchSummary } from "@/api/queries/watches";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { EditWatchSheet } from "./EditWatchSheet";

export function WatchRowMenu({ watch }: { watch: WatchSummary }) {
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const update = useUpdateWatch();
  const del = useDeleteWatch();
  const title = watch.product.title;

  const toggleActive = () =>
    update.mutate(
      { id: watch.id, patch: { active: !watch.active } },
      { onError: (e) => toast.error(e.message) },
    );

  const confirmDelete = () =>
    del.mutate(watch.id, {
      onSuccess: () => toast.success(`Stopped watching ${title}`),
      onError: (e) => toast.error(e.message),
      onSettled: () => setConfirmOpen(false),
    });

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            aria-label={`Actions for ${title}`}
          >
            <MoreHorizontal aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem asChild>
            <Link to={`/products/${watch.product_id}`}>View details</Link>
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => setEditOpen(true)}>
            Edit watch
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={toggleActive}>
            {watch.active ? "Pause" : "Resume"}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            className="text-destructive focus:text-destructive"
            onSelect={() => setConfirmOpen(true)}
          >
            Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <EditWatchSheet
        open={editOpen}
        onOpenChange={setEditOpen}
        productTitle={title}
        watch={watch}
        productId={watch.product_id}
        currency={watch.product.currency}
        stockUnknown={watch.product.in_stock === null && Boolean(watch.last_scraped_at)}
      />
      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Stop watching {title}?</AlertDialogTitle>
            <AlertDialogDescription>
              Your alert history for this product will be removed.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={(e) => {
                e.preventDefault();
                confirmDelete();
              }}
              disabled={del.isPending}
            >
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
