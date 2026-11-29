import type { KeyboardEvent, MouseEvent } from "react";
import { ExternalLink } from "lucide-react";
import { Link } from "react-router";
import type { DiscoveredItem } from "@/api/queries/discovery";
import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatMoney, formatPriceWithCode } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ProductImage } from "../ProductImage";
import { displayPrice, hasVariants } from "./discoveryState";

interface Props {
  item: DiscoveredItem;
  selected: boolean;
  variantId: string | undefined;
  /** Already watched (from the server or after a partial add). */
  watching: boolean;
  /** Product to link to when watching, if known. */
  productId: number | null;
  /** Inline red message from a failed add. */
  failure: string | undefined;
  onToggle: (key: string) => void;
  onVariantChange: (key: string, variantId: string) => void;
  onNavigate: () => void;
}

const stop = (e: MouseEvent | KeyboardEvent) => e.stopPropagation();

function PriceLine({ item, variantId }: { item: DiscoveredItem; variantId?: string }) {
  const price = displayPrice(item, variantId);
  if (price === null) {
    return <p className="text-sm text-muted-foreground">Price unavailable</p>;
  }
  const showRange = variantId === undefined && item.price_max !== null;
  return (
    <p className="text-sm font-semibold tabular-nums">
      {showRange
        ? `${formatMoney(price)}–${formatMoney(item.price_max)} ${item.currency}`
        : formatPriceWithCode(price, item.currency)}
    </p>
  );
}

export function DiscoveryCard({
  item,
  selected,
  variantId,
  watching,
  productId,
  failure,
  onToggle,
  onVariantChange,
  onNavigate,
}: Props) {
  const variants = item.variants ?? [];
  const needsChoice = hasVariants(item) && variantId === undefined;
  const selectable = !watching && !needsChoice;
  const titleId = `discovery-title-${item.key}`;

  const inputId = `discovery-select-${item.key}`;
  const reasonId = `discovery-reason-${item.key}`;
  const reason = watching
    ? "Already on your watchlist"
    : needsChoice
      ? "Choose an option first"
      : null;
  // Clicks on the card body toggle; interactive children handle their own clicks.
  const onCardClick = (e: MouseEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("a, select, input, button")) return;
    if (selectable) onToggle(item.key);
  };

  const box = (
    <span className="absolute left-2 top-2 flex h-5 w-5 items-center justify-center">
      <input
        type="checkbox"
        checked={selected}
        disabled={!selectable}
        onChange={() => onToggle(item.key)}
        id={inputId}
        aria-labelledby={titleId}
        aria-describedby={reason ? reasonId : undefined}
        className="h-5 w-5 cursor-pointer accent-primary disabled:cursor-not-allowed"
      />
      <label htmlFor={inputId} className="sr-only">
        {item.title}
      </label>
      {reason && (
        <span id={reasonId} className="sr-only">
          {reason}
        </span>
      )}
    </span>
  );

  return (
    <div
      data-testid="discovery-card"
      onClick={onCardClick}
      className={cn(
        "flex flex-col overflow-hidden rounded-lg border bg-card text-card-foreground",
        selectable && "cursor-pointer hover:border-primary/50",
        selected && "border-primary ring-1 ring-primary",
        watching && "opacity-60",
        failure && "border-destructive",
      )}
    >
      <div className="relative aspect-square w-full bg-muted">
        <ProductImage
          src={item.image_url}
          alt=""
          size="fill"
          fit="contain"
          className="rounded-none"
        />
        {/* Same tree whether or not the tooltip applies, so the checkbox keeps focus. */}
        <Tooltip>
          <TooltipTrigger asChild>{box}</TooltipTrigger>
          {needsChoice && !watching && (
            <TooltipContent>Choose an option first</TooltipContent>
          )}
        </Tooltip>
        <a
          href={item.url}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`Open ${item.title} in a new tab`}
          onClick={stop}
          onKeyDown={stop}
          className="absolute right-2 top-2 flex h-7 w-7 items-center justify-center rounded-md border bg-background/90 text-muted-foreground shadow-sm hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
        </a>
      </div>
      <div className="flex flex-1 flex-col gap-2 p-3">
        <Tooltip>
          <TooltipTrigger asChild>
            <h3 id={titleId} className="line-clamp-2 text-sm font-medium leading-snug">
              {watching && productId !== null ? (
                <Link
                  to={`/products/${productId}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onNavigate();
                  }}
                  onKeyDown={stop}
                  className="hover:underline focus-visible:underline focus-visible:outline-none"
                >
                  {item.title}
                </Link>
              ) : (
                item.title
              )}
            </h3>
          </TooltipTrigger>
          <TooltipContent className="max-w-xs">{item.title}</TooltipContent>
        </Tooltip>
        <PriceLine item={item} variantId={variantId} />
        {variants.length > 0 && !watching && (
          <select
            aria-label={`Option for ${item.title}`}
            value={variantId ?? ""}
            onChange={(e) => onVariantChange(item.key, e.target.value)}
            onClick={stop}
            onKeyDown={stop}
            className="h-8 w-full rounded-md border border-input bg-background px-2 text-sm ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            <option value="">Choose option</option>
            {variants.map((v) => (
              <option key={v.id} value={v.id}>
                {`${v.title} — ${formatMoney(v.price)}${
                  v.in_stock === false ? " (sold out)" : ""
                }`}
              </option>
            ))}
          </select>
        )}
        <div className="mt-auto flex flex-wrap items-center gap-2">
          {watching && <Badge variant="secondary">Watching</Badge>}
          {!watching && item.price === null && (
            <Tooltip>
              <TooltipTrigger asChild>
                <span>
                  <Badge variant="outline">Checked when added</Badge>
                </span>
              </TooltipTrigger>
              <TooltipContent>
                We&apos;ll fetch the price from the product page.
              </TooltipContent>
            </Tooltip>
          )}
        </div>
        {failure && <p className="text-xs text-destructive">{failure}</p>}
      </div>
    </div>
  );
}
