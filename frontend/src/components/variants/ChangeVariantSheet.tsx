import { useId, useState } from "react";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import type { ProductWithWatch } from "@/api/queries/products";
import {
  useChangeVariant,
  useProductVariants,
  type ProductVariant,
  type ProductVariantsRead,
} from "@/api/queries/variants";
import { ProductImage } from "@/components/products/ProductImage";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { StockBadge } from "@/components/watches/StockBadge";
import { formatMoney } from "@/lib/format";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { cn } from "@/lib/utils";
import {
  findVariant,
  isValueDisabled,
  isValueSoldOut,
  selectionFor,
  selectValue,
  type Selection,
} from "./variantOptions";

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
            <VariantPicker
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

function VariantPicker({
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
  const baseId = useId();
  const change = useChangeVariant();
  const { variants, options, currency } = data;
  const useGroups = options.length > 0 && variants.length > 1;
  const [selection, setSelection] = useState<Selection>(() =>
    selectionFor(variants, options.length, data.current_variant_id),
  );
  const [pickedId, setPickedId] = useState<string | null>(data.current_variant_id);

  if (variants.length <= 1) {
    return (
      <p className="text-sm text-muted-foreground">This product has only one variant.</p>
    );
  }

  const chosen: ProductVariant | null = useGroups
    ? findVariant(variants, selection)
    : (variants.find((v) => v.id === pickedId) ?? null);
  const isCurrent = chosen !== null && chosen.id === data.current_variant_id;

  const confirm = () => {
    if (!chosen) return;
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
    );
  };

  return (
    <div className="space-y-6">
      {useGroups ? (
        options.map((group, g) => (
          <fieldset key={group.name} className="space-y-2">
            <legend className="text-sm font-medium">{group.name}</legend>
            <div className="flex flex-wrap gap-2">
              {group.values.map((value) => {
                const disabled = isValueDisabled(variants, selection, g, value);
                const soldOut = isValueSoldOut(variants, selection, g, value);
                const id = `${baseId}-${g}-${value}`;
                return (
                  <div key={value}>
                    <input
                      id={id}
                      type="radio"
                      name={`${baseId}-${g}`}
                      value={value}
                      className="peer sr-only"
                      checked={selection[g] === value}
                      disabled={disabled}
                      onChange={() =>
                        setSelection((s) => selectValue(variants, s, g, value))
                      }
                    />
                    <label
                      htmlFor={id}
                      className={cn(
                        "inline-flex min-h-9 cursor-pointer items-center rounded-full border px-4 py-1.5 text-sm transition-colors hover:bg-accent",
                        "peer-checked:border-primary peer-checked:bg-primary peer-checked:text-primary-foreground peer-checked:hover:bg-primary",
                        "peer-focus-visible:ring-2 peer-focus-visible:ring-ring peer-focus-visible:ring-offset-2 peer-focus-visible:ring-offset-background",
                        "peer-disabled:cursor-not-allowed peer-disabled:opacity-40 peer-disabled:hover:bg-transparent",
                        soldOut && "text-muted-foreground line-through",
                      )}
                    >
                      {value}
                      {soldOut && <span className="sr-only"> (out of stock)</span>}
                    </label>
                  </div>
                );
              })}
            </div>
          </fieldset>
        ))
      ) : (
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Variant</legend>
          <ul className="space-y-2">
            {variants.map((v) => {
              const id = `${baseId}-v-${v.id}`;
              return (
                <li key={v.id}>
                  <label
                    htmlFor={id}
                    className="flex cursor-pointer items-center gap-3 rounded-md border p-3 text-sm hover:bg-accent has-[:checked]:border-primary has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring"
                  >
                    <input
                      id={id}
                      type="radio"
                      name={`${baseId}-variant`}
                      value={v.id}
                      checked={pickedId === v.id}
                      onChange={() => setPickedId(v.id)}
                    />
                    <span
                      className={cn(
                        "flex-1",
                        v.in_stock === false && "text-muted-foreground line-through",
                      )}
                    >
                      {v.title}
                    </span>
                    <span className="tabular">{formatMoney(v.price, currency)}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        </fieldset>
      )}

      {chosen && (
        <div
          className="flex items-center gap-3 rounded-lg border p-3"
          data-testid="variant-summary"
        >
          <ProductImage
            src={chosen.image_url ?? productImage}
            alt=""
            size="md"
            fit="contain"
          />
          <div className="min-w-0 space-y-1">
            <p className="font-medium">{chosen.title}</p>
            <div className="flex flex-wrap items-center gap-2">
              <span className="tabular text-sm">
                {formatMoney(chosen.price, currency)}
              </span>
              <StockBadge inStock={chosen.in_stock} lastScrapedAt={null} />
              {isCurrent && <Badge variant="outline">Currently tracking</Badge>}
            </div>
          </div>
        </div>
      )}

      <SheetFooter className="gap-2 sm:space-x-0">
        <Button type="button" variant="outline" onClick={onClose}>
          Cancel
        </Button>
        <Button
          type="button"
          disabled={!chosen || isCurrent || change.isPending}
          onClick={confirm}
        >
          {change.isPending && <Loader2 className="animate-spin" aria-hidden="true" />}
          Track this variant
        </Button>
      </SheetFooter>
    </div>
  );
}
