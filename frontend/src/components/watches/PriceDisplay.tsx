import { formatPriceWithCode, priceTone, type Currency } from "@/lib/format";
import { cn } from "@/lib/utils";

const TONE_CLASS = {
  below: "text-price-down",
  above: "text-price-up",
  none: "text-foreground",
} as const;

/** Current price with a currency-code suffix, colored against the watch target. */
export function PriceDisplay({
  price,
  currency,
  target,
  className,
  testId,
}: {
  price: string | null | undefined;
  currency: Currency;
  target?: string | number | null;
  className?: string;
  testId?: string;
}) {
  const tone = priceTone(price, target);
  return (
    <span
      className={cn("tabular", TONE_CLASS[tone], className)}
      data-tone={tone}
      data-testid={testId}
    >
      {formatPriceWithCode(price, currency)}
    </span>
  );
}
