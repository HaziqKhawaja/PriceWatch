import { Badge } from "@/components/ui/badge";

export function StockBadge({ inStock }: { inStock: boolean | null }) {
  if (inStock === null)
    return (
      <Badge variant="outline" className="text-muted-foreground">
        Unknown
      </Badge>
    );
  return inStock ? (
    <Badge variant="secondary">In stock</Badge>
  ) : (
    <Badge variant="outline">Out of stock</Badge>
  );
}
