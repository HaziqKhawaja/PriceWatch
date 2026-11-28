import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "@/api/client";
import { parseApiError } from "@/api/errors";
import { ApiRequestError, unwrap } from "@/api/request";
import type { components } from "@/api/schema";
import { watchKeys } from "./watches";

export type Product = components["schemas"]["ProductRead"];
export type ProductWithWatch = components["schemas"]["ProductWithWatch"];
export type ScrapeStatus = Product["scrape_status"];

export interface AddProductResult {
  product: ProductWithWatch;
  /** true = 201 (new product tracked); false = 200 (product already existed, now on your watchlist). */
  created: boolean;
}

export type Trends = components["schemas"]["TrendsResponse"];
export type TrendPoint = components["schemas"]["TrendPoint"];
export type TrendStats = components["schemas"]["TrendStats"];
export type Snapshot = components["schemas"]["SnapshotRead"];
export type SnapshotPage = components["schemas"]["Page_SnapshotRead_"];

export const HISTORY_PAGE_SIZE = 20;

export const productKeys = {
  detail: (id: number) => ["product", id] as const,
  trends: (id: number, days: number, hours?: number) =>
    ["trends", id, days, hours ?? null] as const,
  history: (id: number) => ["history", id] as const,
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

/** POST /products (scrapes synchronously). Errors carry a `code` (spec 16.7): 400 for URLs the user can fix, 502 when the store failed or refused. */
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

/** GET /products/{id}. A 404 rejects with ApiRequestError status 404. */
export function useProduct(id: number) {
  return useQuery({
    queryKey: productKeys.detail(id),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products/{product_id}", {
          params: { path: { product_id: id } },
        }),
      ),
    enabled: Number.isInteger(id) && id > 0,
  });
}

/** GET /products/{id}/trends?days= (daily normalized series + stats). */
export function useTrends(id: number, days: number, hours?: number) {
  return useQuery({
    queryKey: productKeys.trends(id, days, hours),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products/{product_id}/trends", {
          params: { path: { product_id: id }, query: hours ? { days, hours } : { days } },
        }),
      ),
    enabled: Number.isInteger(id) && id > 0,
    placeholderData: (previous) => previous,
  });
}

/** Raw snapshots, newest first, HISTORY_PAGE_SIZE per page ("Load more" = fetchNextPage). */
export function useHistory(id: number, { enabled = true }: { enabled?: boolean } = {}) {
  return useInfiniteQuery({
    queryKey: productKeys.history(id),
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/products/{product_id}/history", {
          params: {
            path: { product_id: id },
            query: { limit: HISTORY_PAGE_SIZE, offset: pageParam },
          },
        }),
      ),
    initialPageParam: 0,
    getNextPageParam: (last: SnapshotPage) =>
      last.offset + last.items.length < last.total
        ? last.offset + last.items.length
        : undefined,
    enabled: enabled && Number.isInteger(id) && id > 0,
  });
}

/** Same-origin CSV export link (cookie-authenticated GET). `days` null = full history. */
export function historyCsvUrl(
  id: number,
  { days, normalized }: { days: number | null; normalized: boolean },
): string {
  const params = new URLSearchParams();
  if (days !== null) params.set("days", String(days));
  if (normalized) params.set("normalized", "true");
  const qs = params.toString();
  return `/api/v1/products/${id}/history.csv${qs ? `?${qs}` : ""}`;
}
