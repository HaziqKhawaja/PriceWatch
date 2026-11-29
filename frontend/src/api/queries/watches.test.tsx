import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { server } from "@/test/server";
import { createTestQueryClient } from "@/test/utils";
import {
  type WatchSummary,
  type WatchSummaryPage,
  useAllWatches,
  useDeleteWatch,
  useUpdateWatch,
  useWatchSummary,
  watchKeys,
} from "./watches";

function makeSummary(overrides: Partial<WatchSummary> = {}): WatchSummary {
  return {
    id: 1,
    product_id: 10,
    product: {
      id: 10,
      title: "Kettle",
      url: "http://shopalpha.mock/items/1",
      currency: "USD",
      current_price: "39.99",
      in_stock: true,
      image_url: null,
      scrape_status: "ok",
      scrape_error_code: null,
      scrape_error: null,
      next_scrape_at: null,
      supports_variants: false,
    },
    target_price: "35.00",
    notify_on_restock: false,
    notify_by_email: false,
    webhook_url: null,
    active: true,
    price_alert_active: false,
    created_at: "2026-11-01T00:00:00Z",
    retailer: { id: 1, name: "ShopAlpha", domain: "shopalpha.mock" },
    last_scraped_at: "2026-11-27T08:00:00Z",
    trend: { days: 30, points: [], pct_change: null, is_all_time_low: null },
    ...overrides,
  };
}

function page(items: WatchSummary[]): WatchSummaryPage {
  return { items, total: items.length, limit: 50, offset: 0 };
}

function setup() {
  const queryClient = createTestQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { queryClient, wrapper };
}

describe("useWatchSummary", () => {
  it("passes days/limit/offset as query params", async () => {
    let query = "";
    server.use(
      http.get("*/api/v1/watches/summary", ({ request }) => {
        query = new URL(request.url).search;
        return HttpResponse.json(page([makeSummary()]));
      }),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useWatchSummary({ offset: 50 }), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.items).toHaveLength(1);
    const params = new URLSearchParams(query);
    expect(params.get("days")).toBe("30");
    expect(params.get("limit")).toBe("50");
    expect(params.get("offset")).toBe("50");
  });
});

describe("useAllWatches", () => {
  it("requests up to 200 watches", async () => {
    let limit: string | null = null;
    server.use(
      http.get("*/api/v1/watches", ({ request }) => {
        limit = new URL(request.url).searchParams.get("limit");
        return HttpResponse.json({ items: [], total: 0, limit: 200, offset: 0 });
      }),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useAllWatches(), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(limit).toBe("200");
  });
});

describe("useUpdateWatch", () => {
  const key = watchKeys.summary({ days: 30, limit: 50, offset: 0 });

  it("applies the patch optimistically and sends only changed fields", async () => {
    let body: unknown;
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.patch("*/api/v1/watches/1", async ({ request }) => {
        body = await request.json();
        await gate;
        return HttpResponse.json(makeSummary({ active: false }));
      }),
      http.get("*/api/v1/watches/summary", () =>
        HttpResponse.json(page([makeSummary({ active: false })])),
      ),
    );
    const { queryClient, wrapper } = setup();
    queryClient.setQueryData(key, page([makeSummary(), makeSummary({ id: 2 })]));
    const { result } = renderHook(() => useUpdateWatch(), { wrapper });

    act(() =>
      result.current.mutate({ id: 1, patch: { active: false, target_price: null } }),
    );
    await waitFor(() => {
      const items = queryClient.getQueryData<WatchSummaryPage>(key)!.items;
      expect(items[0].active).toBe(false);
      expect(items[0].target_price).toBeNull();
      expect(items[1].active).toBe(true);
    });
    release();
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(body).toEqual({ active: false, target_price: null });
  });

  it("formats an optimistic target price and keeps notify_on_restock", async () => {
    server.use(http.patch("*/api/v1/watches/1", () => new Promise<never>(() => {})));
    const { queryClient, wrapper } = setup();
    queryClient.setQueryData(key, page([makeSummary()]));
    const { result } = renderHook(() => useUpdateWatch(), { wrapper });
    act(() =>
      result.current.mutate({
        id: 1,
        patch: { target_price: "30.5", notify_on_restock: true },
      }),
    );
    await waitFor(() => {
      const item = queryClient.getQueryData<WatchSummaryPage>(key)!.items[0];
      expect(item.target_price).toBe("30.5");
      expect(item.notify_on_restock).toBe(true);
    });
  });

  it("rolls back on error", async () => {
    server.use(
      http.patch("*/api/v1/watches/1", () =>
        HttpResponse.json({ detail: "boom" }, { status: 500 }),
      ),
      http.get("*/api/v1/watches/summary", () =>
        HttpResponse.json(page([makeSummary()])),
      ),
    );
    const { queryClient, wrapper } = setup();
    queryClient.setQueryData(key, page([makeSummary()]));
    const { result } = renderHook(() => useUpdateWatch(), { wrapper });
    act(() => result.current.mutate({ id: 1, patch: { active: false } }));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error?.status).toBe(500);
    expect(queryClient.getQueryData<WatchSummaryPage>(key)!.items[0].active).toBe(true);
  });
});

describe("useDeleteWatch", () => {
  it("deletes and invalidates watch queries", async () => {
    let deleted = false;
    server.use(
      http.delete("*/api/v1/watches/3", () => {
        deleted = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { queryClient, wrapper } = setup();
    queryClient.setQueryData(watchKeys.list, {
      items: [],
      total: 0,
      limit: 200,
      offset: 0,
    });
    const { result } = renderHook(() => useDeleteWatch(), { wrapper });
    await act(() => result.current.mutateAsync(3));
    expect(deleted).toBe(true);
    expect(queryClient.getQueryState(watchKeys.list)?.isInvalidated).toBe(true);
  });

  it("surfaces a 404 as ApiRequestError", async () => {
    server.use(
      http.delete("*/api/v1/watches/9", () =>
        HttpResponse.json({ detail: "Watch not found" }, { status: 404 }),
      ),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useDeleteWatch(), { wrapper });
    await expect(result.current.mutateAsync(9)).rejects.toMatchObject({
      status: 404,
      message: "Watch not found",
    });
  });
});
