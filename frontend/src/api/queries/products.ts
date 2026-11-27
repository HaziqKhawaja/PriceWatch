import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { parseApiError } from "@/api/errors";
import { ApiRequestError } from "@/api/request";
import type { components } from "@/api/schema";
import { watchKeys } from "./watches";

export type Product = components["schemas"]["ProductRead"];
export type ProductWithWatch = components["schemas"]["ProductWithWatch"];

export interface AddProductResult {
  product: ProductWithWatch;
  /** true = 201 (new product tracked); false = 200 (product already existed, now on your watchlist). */
  created: boolean;
}

export const productKeys = {
  detail: (id: number) => ["product", id] as const,
};

async function addProduct(url: string): Promise<AddProductResult> {
  let result;
  try {
    result = await api.POST("/api/v1/products", { body: { url } });
  } catch {
    throw new ApiRequestError(parseApiError(undefined, 0));
  }
  const { data, error, response } = result;
  if (!response.ok || !data)
    throw new ApiRequestError(parseApiError(error, response.status));
  return { product: data, created: response.status === 201 };
}

/** POST /products (scrapes synchronously). Errors: 400 unsupported retailer, 422 bad URL, 502 scrape failed. */
export function useAddProduct() {
  const queryClient = useQueryClient();
  return useMutation<AddProductResult, ApiRequestError, string>({
    mutationFn: addProduct,
    onSuccess: ({ product }) => {
      queryClient.setQueryData(productKeys.detail(product.id), product);
      return queryClient.invalidateQueries({ queryKey: watchKeys.all });
    },
  });
}
