import { useEffect, useState } from "react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatCountdown, formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Live "Time until next update" countdown to the product's next scheduled scrape. */
export function NextUpdateCountdown({
  nextScrapeAt,
  className,
}: {
  nextScrapeAt: string | null;
  className?: string;
}) {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    if (!nextScrapeAt) return;
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, [nextScrapeAt]);

  if (!nextScrapeAt) {
    return (
      <span
        className={cn("text-sm text-muted-foreground", className)}
        data-testid="next-update"
      >
        Time until next update: not scheduled
      </span>
    );
  }

  // The scheduler checks for due products every 15 minutes, so a due product
  // may wait a few minutes before it is actually scraped.
  const remaining = formatCountdown(nextScrapeAt, now);
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          className={cn("text-sm text-muted-foreground tabular-nums", className)}
          data-testid="next-update"
        >
          Time until next update: {remaining ?? "any moment now"}
        </span>
      </TooltipTrigger>
      <TooltipContent>{formatDateTime(nextScrapeAt)}</TooltipContent>
    </Tooltip>
  );
}
