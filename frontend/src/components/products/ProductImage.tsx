import { useEffect, useState } from "react";
import { Package, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

const SIZES = {
  xs: "h-6 w-6",
  sm: "h-10 w-10",
  md: "h-14 w-14",
  lg: "h-16 w-16 md:h-24 md:w-24",
  /** Fills a sized parent (e.g. an aspect-square box). */
  fill: "h-full w-full",
} as const;

interface Props {
  src: string | null | undefined;
  /** Empty alt marks the image decorative (e.g. next to a visible title). */
  alt: string;
  size: keyof typeof SIZES;
  fit?: "cover" | "contain";
  /** Icon shown when there is no image (default: a package). */
  placeholderIcon?: LucideIcon;
  className?: string;
}

export function ProductImage({
  src,
  alt,
  size,
  fit = "cover",
  placeholderIcon: Placeholder = Package,
  className,
}: Props) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  const showImage = Boolean(src) && !failed;
  return (
    <div
      className={cn(
        "flex shrink-0 items-center justify-center overflow-hidden rounded-md bg-muted text-muted-foreground",
        SIZES[size],
        className,
      )}
      {...(!showImage &&
        (alt ? { role: "img", "aria-label": alt } : { "aria-hidden": true }))}
      data-testid={showImage ? undefined : "product-image-placeholder"}
    >
      {showImage ? (
        <img
          src={src as string}
          alt={alt}
          loading="lazy"
          decoding="async"
          onError={() => setFailed(true)}
          className={cn(
            "h-full w-full",
            fit === "cover" ? "object-cover" : "object-contain",
          )}
        />
      ) : (
        <Placeholder className="h-1/2 w-1/2" aria-hidden="true" />
      )}
    </div>
  );
}
