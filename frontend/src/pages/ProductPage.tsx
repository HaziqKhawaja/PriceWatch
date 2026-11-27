import { useParams } from "react-router";

export function ProductPage() {
  const { productId } = useParams();
  return (
    <div className="space-y-2" data-product-id={productId}>
      <h1 className="text-2xl font-semibold tracking-tight">Product</h1>
      <p className="text-sm text-muted-foreground">Coming in F4.</p>
    </div>
  );
}
