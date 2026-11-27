import { Badge } from "@/components/ui/badge";

export function StockBadge({ inStock }: { inStock: boolean | null }) {
  if (inStock === null)
    return (
      <Badge variant="outline" className="whitespace-nowrap text-muted-foreground">
        Unknown
      </Badge>
    );
  return inStock ? (
    <Badge variant="secondary" className="whitespace-nowrap">
      In stock
    </Badge>
  ) : (
    <Badge variant="outline" className="whitespace-nowrap">
      Out of stock
    </Badge>
  );
}
