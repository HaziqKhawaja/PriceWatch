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

export type Notification = components["schemas"]["NotificationRead"];
export type NotificationPage = components["schemas"]["Page_NotificationRead_"];
export type NotificationType = "price_drop" | "restock";

export const NOTIFICATION_POLL_MS = 45_000;
export const INBOX_PAGE_SIZE = 20;

export interface NotificationListParams {
  unread?: boolean;
  limit?: number;
  offset?: number;
}

export const notificationKeys = {
  all: ["notifications"] as const,
  unreadCount: ["notifications", "unreadCount"] as const,
  list: (params: Required<NotificationListParams>) =>
    ["notifications", "list", params] as const,
  lists: ["notifications", "list"] as const,
};

function fetchNotifications(params: Required<NotificationListParams>) {
  return unwrap(api.GET("/api/v1/notifications", { params: { query: params } }));
}

/**
 * Unread total, polled every 45s while the tab is visible. `data.items[0]` is the
 * newest unread notification (used for the "New alert" toast).
 */
export function useUnreadCount({ poll = true }: { poll?: boolean } = {}) {
  return useQuery({
    queryKey: notificationKeys.unreadCount,
    queryFn: () => fetchNotifications({ unread: true, limit: 1, offset: 0 }),
    refetchInterval: poll ? NOTIFICATION_POLL_MS : false,
    refetchIntervalInBackground: false,
  });
}

/** A page of notifications (bell popover, alert strip, inbox). */
export function useNotifications(
  { unread = false, limit = INBOX_PAGE_SIZE, offset = 0 }: NotificationListParams = {},
  { enabled = true }: { enabled?: boolean } = {},
) {
  const params = { unread, limit, offset };
  return useQuery({
    queryKey: notificationKeys.list(params),
    queryFn: () => fetchNotifications(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

type ListSnapshot = Array<[QueryKey, NotificationPage | undefined]>;

/**
 * POST /notifications/{id}/read. Optimistically sets read_at in every cached list
 * (unread lists drop the item and decrement total) and decrements the unread count;
 * rolls back on error, refetches notifications afterwards.
 */
export function useMarkRead() {
  const queryClient = useQueryClient();
  return useMutation<Notification, ApiRequestError, number, { snapshot: ListSnapshot }>({
    mutationFn: (id) =>
      unwrap(
        api.POST("/api/v1/notifications/{notification_id}/read", {
          params: { path: { notification_id: id } },
        }),
      ),
    onMutate: async (id) => {
      await queryClient.cancelQueries({ queryKey: notificationKeys.all });
      const snapshot = queryClient.getQueriesData<NotificationPage>({
        queryKey: notificationKeys.all,
      });
      const readAt = new Date().toISOString();
      // Unknown in cache → assume unread (callers only mark unread items read).
      const cached = snapshot
        .flatMap(([, page]) => page?.items ?? [])
        .find((n) => n.id === id);
      const wasUnread = cached ? cached.read_at === null : true;
      for (const [key, page] of snapshot) {
        if (!page) continue;
        const target = page.items.find((n) => n.id === id);
        const isUnreadQuery =
          key[1] === "unreadCount" ||
          (key[1] === "list" && (key[2] as NotificationListParams | undefined)?.unread);
        if (isUnreadQuery) {
          queryClient.setQueryData<NotificationPage>(key, {
            ...page,
            items: page.items.filter((n) => n.id !== id),
            total: wasUnread ? Math.max(0, page.total - 1) : page.total,
          });
        } else if (target) {
          queryClient.setQueryData<NotificationPage>(key, {
            ...page,
            items: page.items.map((n) =>
              n.id === id ? { ...n, read_at: n.read_at ?? readAt } : n,
            ),
          });
        }
      }
      return { snapshot };
    },
    onError: (_error, _id, context) => {
      context?.snapshot.forEach(([key, data]) => queryClient.setQueryData(key, data));
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: notificationKeys.all }),
  });
}
