import { Download } from "lucide-react";
import { historyCsvUrl } from "@/api/queries/products";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { RANGES, type RangeKey } from "@/lib/ranges";

export function CsvDownloadMenu({
  productId,
  rangeKey,
}: {
  productId: number;
  rangeKey: RangeKey;
}) {
  const range = RANGES.find((r) => r.key === rangeKey) ?? RANGES[0];
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm">
          <Download aria-hidden="true" />
          Download CSV
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel>Range: {range.label}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <a
            href={historyCsvUrl(productId, { days: range.days, normalized: false })}
            download
          >
            Raw snapshots
          </a>
        </DropdownMenuItem>
        <DropdownMenuItem asChild>
          <a
            href={historyCsvUrl(productId, { days: range.days, normalized: true })}
            download
          >
            Daily normalized
          </a>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
