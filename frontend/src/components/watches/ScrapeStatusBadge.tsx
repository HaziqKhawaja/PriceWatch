import type { ScrapeStatus } from "@/api/queries/products";
import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

const LABELS: Record<Exclude<ScrapeStatus, "ok">, string> = {
  blocked: "Blocked by site",
  disallowed: "Disallowed by robots.txt",
  fetch_failed: "Fetch failing",
  parse_failed: "Can't read page",
};

export interface ScrapeStatusBadgeProps {
  status: ScrapeStatus | null | undefined;
  error?: string | null;
  code?: string | null;
}

/** Warning badge for a product whose last scrape failed; renders nothing when `ok`. */
export function ScrapeStatusBadge({ status, error, code }: ScrapeStatusBadgeProps) {
  if (!status || status === "ok") return null;
  const label = LABELS[status] ?? status;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge
          variant="outline"
          tabIndex={0}
          className="whitespace-nowrap border-destructive/50 text-destructive"
        >
          {label}
        </Badge>
      </TooltipTrigger>
      <TooltipContent>{error || code || status}</TooltipContent>
    </Tooltip>
  );
}
