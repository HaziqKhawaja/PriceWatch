import { useId, useState } from "react";
import { Loader2 } from "lucide-react";
import type { ProductVariant, VariantOption } from "@/api/queries/variants";
import { ProductImage } from "@/components/products/ProductImage";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StockBadge } from "@/components/watches/StockBadge";
import { formatMoney, type Currency } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  findVariant,
  isValueDisabled,
  isValueSoldOut,
  selectionFor,
  selectValue,
  type Selection,
} from "./variantOptions";

export interface VariantPickerProps {
  options: VariantOption[];
  variants: ProductVariant[];
  currency: Currency;
  /** The variant already tracked (preselected, cannot be re-confirmed); null when adding. */
  currentVariantId: string | null;
  /** Shown when the chosen variant has no image of its own. */
  fallbackImage?: string | null;
  confirmLabel: string;
  pending?: boolean;
  /** Inline error shown above the buttons. */
  error?: string | null;
  onConfirm: (variant: ProductVariant) => void;
  /** Renders a Cancel button when given. */
  onCancel?: () => void;
}

export function VariantPicker({
  options,
  variants,
  currency,
  currentVariantId,
  fallbackImage = null,
  confirmLabel,
  pending = false,
  error = null,
  onConfirm,
  onCancel,
}: VariantPickerProps) {
  const baseId = useId();
  const useGroups = options.length > 0 && variants.length > 1;
  const [selection, setSelection] = useState<Selection>(() =>
    selectionFor(variants, options.length, currentVariantId),
  );
  const [pickedId, setPickedId] = useState<string | null>(currentVariantId);

  if (variants.length <= 1) {
    return (
      <p className="text-sm text-muted-foreground">This product has only one variant.</p>
    );
  }

  const chosen: ProductVariant | null = useGroups
    ? findVariant(variants, selection)
    : (variants.find((v) => v.id === pickedId) ?? null);
  const isCurrent = chosen !== null && chosen.id === currentVariantId;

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
            src={chosen.image_url ?? fallbackImage}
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

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {/* Pinned to the bottom of the scrolling dialog/sheet (both p-6) so the confirm
          button stays reachable however many variants there are. */}
      <div
        data-testid="variant-actions"
        className="sticky -bottom-6 -mx-6 -mb-6 flex flex-col-reverse gap-2 border-t bg-background px-6 pb-6 pt-4 sm:flex-row sm:justify-end"
      >
        {onCancel && (
          <Button type="button" variant="outline" disabled={pending} onClick={onCancel}>
            Cancel
          </Button>
        )}
        <Button
          type="button"
          disabled={!chosen || isCurrent || pending}
          onClick={() => chosen && onConfirm(chosen)}
        >
          {pending && <Loader2 className="animate-spin" aria-hidden="true" />}
          {confirmLabel}
        </Button>
      </div>
    </div>
  );
}
