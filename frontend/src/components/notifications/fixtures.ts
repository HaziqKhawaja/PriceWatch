import { http, HttpResponse } from "msw";
import type { Notification, NotificationPage } from "@/api/queries/notifications";

export function note(id: number, over: Partial<Notification> = {}): Notification {
  return {
    id,
    watch_id: id,
    product_id: id + 100,
    product_title: `Product ${id}`,
    type: "price_drop",
    message: `Dropped to $29.99 on item ${id}`,
    currency: "USD",
    price: "29.99",
    created_at: "2026-11-27T08:00:00Z",
    delivered: false,
    delivery_error: null,
    email_status: null,
    email_error: null,
    read_at: null,
    ...over,
  };
}

export function pageOf(
  items: Notification[],
  total = items.length,
  offset = 0,
  limit = 20,
): NotificationPage {
  return { items, total, limit, offset };
}

/** Default handler: no unread alerts, everything empty. */
export function emptyNotificationsHandler() {
  return http.get("*/api/v1/notifications", () => HttpResponse.json(pageOf([])));
}
