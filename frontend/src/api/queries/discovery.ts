import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "@/api/client";
import { type ApiRequestError, unwrap } from "@/api/request";
import type { components } from "@/api/schema";
import { watchKeys } from "./watches";

export type DiscoveryRead = components["schemas"]["DiscoveryRead"];
export type DiscoveredItem = components["schemas"]["DiscoveredItem"];
export type DiscoveredVariant = components["schemas"]["DiscoveredVariant"];
export type DiscoveryAddItem = components["schemas"]["DiscoveryAddItem"];
export type SiteSuggestion = components["schemas"]["SiteSuggestion"];
export type SiteSuggestRead = components["schemas"]["SiteSuggestRead"];
export type DiscoveryAddResult = components["schemas"]["DiscoveryAddResult"];

export interface DiscoveryAddVars {
  discoveryId: string;
  items: DiscoveryAddItem[];
}

/**
 * POST /discover (SPEC 19). Results live in component state: the server cache is the
 * source of truth. Errors are coded (400/502) or carry `retryAfter` (429).
 */
export function useDiscover() {
  return useMutation<DiscoveryRead, ApiRequestError, string>({
    mutationFn: (url) => unwrap(api.POST("/api/v1/discover", { body: { url } })),
  });
}

/** POST /discover/{id}/add. Per-item failures come back in `failed[]` of a 200. */
export function useDiscoveryAdd() {
  const queryClient = useQueryClient();
  return useMutation<DiscoveryAddResult, ApiRequestError, DiscoveryAddVars>({
    mutationFn: ({ discoveryId, items }) =>
      unwrap(
        api.POST("/api/v1/discover/{discovery_id}/add", {
          params: { path: { discovery_id: discoveryId } },
          body: { items },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: watchKeys.all }),
  });
}

/**
 * GET /discover/suggest (SPEC 19.11): company-name suggestions. `q` is the already
 * debounced text; `enabled` is false for short or URL-like input. Errors (including 429)
 * are not retried: the dropdown just closes.
 */
export function useSiteSuggestions(q: string, enabled: boolean) {
  return useQuery<SiteSuggestRead, ApiRequestError>({
    queryKey: ["site-suggest", q],
    queryFn: () =>
      unwrap(api.GET("/api/v1/discover/suggest", { params: { query: { q } } })),
    enabled,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    retry: false,
  });
}
