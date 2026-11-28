import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
} from "@tanstack/react-query";
import { api } from "@/api/client";
import { type ApiRequestError, unwrap } from "@/api/request";
import type { components } from "@/api/schema";

export type Watch = components["schemas"]["WatchRead"];
export type WatchSummary = components["schemas"]["WatchSummaryRead"];
export type WatchUpdate = components["schemas"]["WatchUpdate"];
export type WatchSummaryPage = components["schemas"]["Page_WatchSummaryRead_"];

export interface SummaryParams {
  days?: number;
  limit?: number;
  offset?: number;
}

export const watchKeys = {
  all: ["watches"] as const,
  summaries: ["watches", "summary"] as const,
  summary: (params: Required<SummaryParams>) => ["watches", "summary", params] as const,
  list: ["watches", "all"] as const,
};

/** Watchlist rows with sparkline trend (GET /watches/summary). Keeps the previous page while paginating. */
export function useWatchSummary({
  days = 30,
  limit = 50,
  offset = 0,
}: SummaryParams = {}) {
  const params = { days, limit, offset };
  return useQuery({
    queryKey: watchKeys.summary(params),
    queryFn: async () =>
      unwrap(api.GET("/api/v1/watches/summary", { params: { query: params } })),
    placeholderData: keepPreviousData,
  });
}

/** All of the user's watches (max 200), used to find the watch for a product. */
export function useAllWatches() {
  return useQuery({
    queryKey: watchKeys.list,
    queryFn: () =>
      unwrap(api.GET("/api/v1/watches", { params: { query: { limit: 200 } } })),
  });
}

export interface UpdateWatchVars {
  id: number;
  /** Only changed fields; explicit null clears target_price / webhook_url. */
  patch: WatchUpdate;
}

type Snapshot = Array<[QueryKey, WatchSummaryPage | undefined]>;

/**
 * PATCH /watches/{id}. Optimistically applies `active`, `notify_on_restock`, `notify_by_email` and
 * `target_price` to cached summary rows, rolls back on error, refetches after.
 */
export function useUpdateWatch() {
  const queryClient = useQueryClient();
  return useMutation<Watch, ApiRequestError, UpdateWatchVars, { snapshot: Snapshot }>({
    mutationFn: ({ id, patch }) =>
      unwrap(
        api.PATCH("/api/v1/watches/{watch_id}", {
          params: { path: { watch_id: id } },
          body: patch,
        }),
      ),
    onMutate: async ({ id, patch }) => {
      await queryClient.cancelQueries({ queryKey: watchKeys.summaries });
      const snapshot = queryClient.getQueriesData<WatchSummaryPage>({
        queryKey: watchKeys.summaries,
      });
      const optimistic: Partial<WatchSummary> = {};
      if (patch.active !== undefined && patch.active !== null)
        optimistic.active = patch.active;
      if (patch.notify_on_restock !== undefined && patch.notify_on_restock !== null)
        optimistic.notify_on_restock = patch.notify_on_restock;
      if (patch.notify_by_email !== undefined && patch.notify_by_email !== null)
        optimistic.notify_by_email = patch.notify_by_email;
      if (patch.target_price !== undefined)
        optimistic.target_price =
          patch.target_price === null ? null : String(patch.target_price);
      queryClient.setQueriesData<WatchSummaryPage>(
        { queryKey: watchKeys.summaries },
        (page) =>
          page && {
            ...page,
            items: page.items.map((w) => (w.id === id ? { ...w, ...optimistic } : w)),
          },
      );
      return { snapshot };
    },
    onError: (_error, _vars, context) => {
      context?.snapshot.forEach(([key, data]) => queryClient.setQueryData(key, data));
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: watchKeys.all }),
  });
}

/** DELETE /watches/{id}; refetches watch queries afterwards. */
export function useDeleteWatch() {
  const queryClient = useQueryClient();
  return useMutation<void, ApiRequestError, number>({
    mutationFn: async (id) => {
      await unwrap(
        api.DELETE("/api/v1/watches/{watch_id}", { params: { path: { watch_id: id } } }),
      );
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: watchKeys.all }),
  });
}

/**
 * POST /watches body. openapi-typescript marks server-defaulted fields as required;
 * `notify_on_restock` defaults to false on the server, so it is optional here.
 */
export type WatchCreate = Omit<
  components["schemas"]["WatchCreate"],
  "notify_on_restock" | "notify_by_email"
> & {
  notify_on_restock?: boolean;
  notify_by_email?: boolean;
};

/** The user's watch for a product, from useAllWatches data (undefined while loading, null if none). */
export function findWatchForProduct(
  watches: { items: Watch[] } | undefined,
  productId: number,
): Watch | null | undefined {
  if (!watches) return undefined;
  return watches.items.find((w) => w.product_id === productId) ?? null;
}

/** POST /watches. 409 = already watching; 404 = unknown product. */
export function useCreateWatch() {
  const queryClient = useQueryClient();
  return useMutation<Watch, ApiRequestError, WatchCreate>({
    mutationFn: (body) =>
      unwrap(
        api.POST("/api/v1/watches", {
          body: { notify_on_restock: false, notify_by_email: false, ...body },
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: watchKeys.all }),
  });
}
