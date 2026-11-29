import { toast } from "sonner";
import type { ProductWithWatch } from "@/api/queries/products";
import {
  useChangeVariant,
  useProductVariants,
  type ProductVariantsRead,
} from "@/api/queries/variants";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { VariantPicker } from "./VariantPicker";

export interface ChangeVariantSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  watchId: number;
  productId: number;
  productTitle: string;
  /** Product image, used when the chosen variant has none. */
  productImage?: string | null;
  /** Called after the watch moved (the product page navigates to the new product). */
  onChanged?: (product: ProductWithWatch) => void;
}

export function ChangeVariantSheet({
  open,
  onOpenChange,
  watchId,
  productId,
  productTitle,
  productImage = null,
  onChanged,
}: ChangeVariantSheetProps) {
  const wide = useMediaQuery("(min-width: 640px)");
  const query = useProductVariants(productId, { enabled: open });

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side={wide ? "right" : "bottom"}
        className="max-h-[85vh] overflow-y-auto sm:max-h-none sm:max-w-md"
      >
        <SheetHeader>
          <SheetTitle>Change variant</SheetTitle>
          <SheetDescription>{productTitle}</SheetDescription>
        </SheetHeader>
        <div className="mt-6">
          {query.isPending ? (
            <div className="space-y-3" aria-busy="true" data-testid="variants-loading">
              <Skeleton className="h-5 w-20" />
              <div className="flex gap-2">
                <Skeleton className="h-9 w-20 rounded-full" />
                <Skeleton className="h-9 w-20 rounded-full" />
                <Skeleton className="h-9 w-20 rounded-full" />
              </div>
              <Skeleton className="h-5 w-24" />
              <div className="flex gap-2">
                <Skeleton className="h-9 w-20 rounded-full" />
                <Skeleton className="h-9 w-20 rounded-full" />
              </div>
            </div>
          ) : query.isError ? (
            <Alert variant="destructive">
              <AlertDescription className="space-y-2">
                <p>{query.error.message}</p>
                {query.error.status !== 429 && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void query.refetch()}
                  >
                    Try again
                  </Button>
                )}
              </AlertDescription>
            </Alert>
          ) : (
            <ChangeVariantBody
              key={`${watchId}-${query.data.current_variant_id ?? "none"}`}
              data={query.data}
              watchId={watchId}
              productImage={productImage}
              onClose={() => onOpenChange(false)}
              onChanged={onChanged}
            />
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}

function ChangeVariantBody({
  data,
  watchId,
  productImage,
  onClose,
  onChanged,
}: {
  data: ProductVariantsRead;
  watchId: number;
  productImage: string | null;
  onClose: () => void;
  onChanged?: (product: ProductWithWatch) => void;
}) {
  const change = useChangeVariant();
  return (
    <VariantPicker
      options={data.options}
      variants={data.variants}
      currency={data.currency}
      currentVariantId={data.current_variant_id}
      fallbackImage={productImage}
      confirmLabel="Track this variant"
      pending={change.isPending}
      onCancel={onClose}
      onConfirm={(chosen) =>
        change.mutate(
          { watchId, variantId: chosen.id },
          {
            onSuccess: (product) => {
              toast.success(`Now tracking ${chosen.title}`);
              onClose();
              onChanged?.(product);
            },
            onError: (error) => toast.error(error.message),
          },
        )
      }
    />
  );
}
