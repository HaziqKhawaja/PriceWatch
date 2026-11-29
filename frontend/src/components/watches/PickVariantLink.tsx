import { useState } from "react";
import type { WatchSummary } from "@/api/queries/watches";
import { Button } from "@/components/ui/button";
import { ChangeVariantSheet } from "@/components/variants/ChangeVariantSheet";

/** "Pick a variant" link next to the status badge of a `variant_required` row (SPEC 20.1). */
export function PickVariantLink({ watch }: { watch: WatchSummary }) {
  const [open, setOpen] = useState(false);
  const { product } = watch;
  if (!product.supports_variants || product.scrape_error_code !== "variant_required")
    return null;
  return (
    <>
      <Button
        type="button"
        variant="link"
        className="h-auto p-0 text-xs"
        aria-label={`Pick a variant for ${product.title}`}
        onClick={() => setOpen(true)}
      >
        Pick a variant
      </Button>
      <ChangeVariantSheet
        open={open}
        onOpenChange={setOpen}
        watchId={watch.id}
        productId={watch.product_id}
        productTitle={product.title}
        productImage={product.image_url}
      />
    </>
  );
}
