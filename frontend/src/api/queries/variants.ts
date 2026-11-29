import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { type ApiRequestError, unwrap } from "@/api/request";
import type { components } from "@/api/schema";
import { productKeys, type ProductWithWatch } from "./products";

export type ProductVariantsRead = components["schemas"]["ProductVariantsRead"];
export type ProductVariant = components["schemas"]["ProductVariant"];
export type VariantOption = components["schemas"]["VariantOption"];
export type ChangeVariantRequest = components["schemas"]["ChangeVariantRequest"];

export const variantKeys = {
  list: (productId: number) => ["products", productId, "variants"] as const,
};

/** GET /products/{id}/variants (SPEC 20.3). Fetched only while the sheet is open. */
export function useProductVariants(productId: number, { enabled }: { enabled: boolean }) {
  return useQuery<ProductVariantsRead, ApiRequestError>({
    queryKey: variantKeys.list(productId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products/{product_id}/variants", {
          params: { path: { product_id: productId } },
        }),
      ),
    enabled,
    staleTime: 5 * 60_000,
  });
}

export interface ChangeVariantVars {
  watchId: number;
  variantId: string;
}

/** POST /watches/{id}/variant: moves the watch to the chosen variant's product. */
export function useChangeVariant() {
  const queryClient = useQueryClient();
  return useMutation<ProductWithWatch, ApiRequestError, ChangeVariantVars>({
    mutationFn: ({ watchId, variantId }) =>
      unwrap(
        api.POST("/api/v1/watches/{watch_id}/variant", {
          params: { path: { watch_id: watchId } },
          body: { variant_id: variantId } satisfies ChangeVariantRequest,
        }),
      ),
    onSuccess: (product) => {
      queryClient.setQueryData(productKeys.detail(product.id), product);
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: ["watches"] }),
        queryClient.invalidateQueries({ queryKey: ["products"] }),
        queryClient.invalidateQueries({ queryKey: ["product"] }),
        queryClient.invalidateQueries({ queryKey: ["history"] }),
        queryClient.invalidateQueries({ queryKey: ["trends"] }),
      ]);
    },
  });
}
