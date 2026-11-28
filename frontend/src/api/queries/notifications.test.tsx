import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { server } from "@/test/server";
import { createTestQueryClient } from "@/test/utils";
import {
  notificationKeys,
  useMarkRead,
  useNotifications,
  useUnreadCount,
  type Notification,
  type NotificationPage,
} from "./notifications";

function wrapperWith() {
  const queryClient = createTestQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { queryClient, wrapper };
}

function note(id: number, overrides: Partial<Notification> = {}): Notification {
  return {
    id,
    watch_id: 1,
    product_id: 7,
    product_title: "Widget",
    currency: "USD",
    type: "price_drop",
    message: `Widget dropped to $${30 + id}.00`,
    price: `${30 + id}.00`,
    created_at: "2026-11-27T08:00:00Z",
    delivered: false,
    delivery_error: null,
    email_status: null,
    email_error: null,
    read_at: null,
    ...overrides,
  };
}

function page(items: Notification[], total = items.length): NotificationPage {
  return { items, total, limit: 20, offset: 0 };
}

describe("useUnreadCount", () => {
  it("requests unread=true&limit=1 and exposes the total", async () => {
    let query = "";
    server.use(
      http.get("*/api/v1/notifications", ({ request }) => {
        query = new URL(request.url).search;
        return HttpResponse.json(page([note(1)], 4));
      }),
    );
    const { wrapper } = wrapperWith();
    const { result } = renderHook(() => useUnreadCount({ poll: false }), { wrapper });
    await waitFor(() => expect(result.current.data?.total).toBe(4));
    const params = new URLSearchParams(query);
    expect(params.get("unread")).toBe("true");
    expect(params.get("limit")).toBe("1");
  });
});

describe("useNotifications", () => {
  it("passes unread/limit/offset and stays idle when disabled", async () => {
    const seen: string[] = [];
    server.use(
      http.get("*/api/v1/notifications", ({ request }) => {
        seen.push(new URL(request.url).search);
        return HttpResponse.json(page([note(1)]));
      }),
    );
    const { wrapper } = wrapperWith();
    const disabled = renderHook(() => useNotifications({}, { enabled: false }), {
      wrapper,
    });
    expect(disabled.result.current.fetchStatus).toBe("idle");

    const { result } = renderHook(
      () => useNotifications({ unread: false, limit: 20, offset: 40 }),
      { wrapper },
    );
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(seen).toHaveLength(1);
    const params = new URLSearchParams(seen[0]);
    expect(params.get("unread")).toBe("false");
    expect(params.get("offset")).toBe("40");
  });
});

describe("useMarkRead", () => {
  function seed(queryClient: ReturnType<typeof createTestQueryClient>) {
    const allKey = notificationKeys.list({ unread: false, limit: 20, offset: 0 });
    const unreadKey = notificationKeys.list({ unread: true, limit: 5, offset: 0 });
    queryClient.setQueryData(
      allKey,
      page([note(1), note(2, { read_at: "2026-11-26T00:00:00Z" })]),
    );
    queryClient.setQueryData(unreadKey, page([note(1)], 3));
    queryClient.setQueryData(notificationKeys.unreadCount, page([note(1)], 3));
    return { allKey, unreadKey };
  }

  it("optimistically marks read everywhere and decrements unread totals", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.post("*/api/v1/notifications/1/read", async () => {
        await gate;
        return HttpResponse.json(note(1, { read_at: "2026-11-27T09:00:00Z" }));
      }),
      http.get("*/api/v1/notifications", () => HttpResponse.json(page([]))),
    );
    const { queryClient, wrapper } = wrapperWith();
    const { allKey, unreadKey } = seed(queryClient);
    const { result } = renderHook(() => useMarkRead(), { wrapper });

    act(() => result.current.mutate(1));
    await waitFor(() =>
      expect(queryClient.getQueryData<NotificationPage>(unreadKey)?.items).toEqual([]),
    );
    expect(queryClient.getQueryData<NotificationPage>(unreadKey)?.total).toBe(2);
    expect(
      queryClient.getQueryData<NotificationPage>(notificationKeys.unreadCount)?.total,
    ).toBe(2);
    expect(
      queryClient.getQueryData<NotificationPage>(allKey)?.items[0].read_at,
    ).not.toBeNull();
    release();
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
  });

  it("does not decrement unread totals for an already-read notification", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.post("*/api/v1/notifications/2/read", async () => {
        await gate;
        return HttpResponse.json(note(2, { read_at: "2026-11-26T00:00:00Z" }));
      }),
      http.get("*/api/v1/notifications", () => HttpResponse.json(page([]))),
    );
    const { queryClient, wrapper } = wrapperWith();
    seed(queryClient);
    const { result } = renderHook(() => useMarkRead(), { wrapper });
    act(() => result.current.mutate(2));
    await waitFor(() => expect(result.current.isPending).toBe(true));
    expect(
      queryClient.getQueryData<NotificationPage>(notificationKeys.unreadCount)?.total,
    ).toBe(3);
    release();
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
  });

  it("rolls back on error", async () => {
    server.use(
      http.post("*/api/v1/notifications/1/read", () =>
        HttpResponse.json({ detail: "boom" }, { status: 500 }),
      ),
      http.get("*/api/v1/notifications", () => HttpResponse.json(page([note(1)], 3))),
    );
    const { queryClient, wrapper } = wrapperWith();
    const { unreadKey } = seed(queryClient);
    const { result } = renderHook(() => useMarkRead(), { wrapper });
    act(() => result.current.mutate(1));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(queryClient.getQueryData<NotificationPage>(unreadKey)?.total).toBe(3);
    expect(queryClient.getQueryData<NotificationPage>(unreadKey)?.items).toHaveLength(1);
  });
});
