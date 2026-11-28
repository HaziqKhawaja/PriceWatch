import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { server } from "@/test/server";
import { createTestQueryClient } from "@/test/utils";
import { historyCsvUrl, useHistory, useProduct, useTrends } from "./products";
import { findWatchForProduct, useCreateWatch, watchKeys, type Watch } from "./watches";

function wrapperWith() {
  const queryClient = createTestQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { queryClient, wrapper };
}

describe("useProduct", () => {
  it("rejects with status 404 for an unknown product", async () => {
    server.use(
      http.get("*/api/v1/products/99", () =>
        HttpResponse.json({ detail: "Product not found" }, { status: 404 }),
      ),
    );
    const { wrapper } = wrapperWith();
    const { result } = renderHook(() => useProduct(99), { wrapper });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toMatchObject({ status: 404 });
  });

  it("does not fetch for an invalid id", () => {
    const { wrapper } = wrapperWith();
    const { result } = renderHook(() => useProduct(Number.NaN), { wrapper });
    expect(result.current.fetchStatus).toBe("idle");
  });
});

describe("useTrends", () => {
  it("sends days and keeps previous data while switching range", async () => {
    const seen: string[] = [];
    server.use(
      http.get("*/api/v1/products/4/trends", ({ request }) => {
        const days = new URL(request.url).searchParams.get("days")!;
        seen.push(days);
        return HttpResponse.json({
          product_id: 4,
          days: Number(days),
          include_outliers: false,
          series: [],
          stats: {},
        });
      }),
    );
    const { wrapper } = wrapperWith();
    const { result, rerender } = renderHook(({ days }) => useTrends(4, days), {
      wrapper,
      initialProps: { days: 90 },
    });
    await waitFor(() => expect(result.current.data?.days).toBe(90));
    rerender({ days: 7 });
    expect(result.current.data?.days).toBe(90);
    await waitFor(() => expect(result.current.data?.days).toBe(7));
    expect(seen).toEqual(["90", "7"]);
  });
});

describe("useHistory", () => {
  it("pages by offset until total is reached", async () => {
    const offsets: string[] = [];
    server.use(
      http.get("*/api/v1/products/4/history", ({ request }) => {
        const url = new URL(request.url);
        const offset = Number(url.searchParams.get("offset"));
        offsets.push(String(offset));
        const count = offset === 0 ? 20 : 5;
        return HttpResponse.json({
          items: Array.from({ length: count }, (_, i) => ({
            scraped_at: `2026-11-${String(27 - Math.floor((offset + i) / 24)).padStart(2, "0")}T00:00:00Z`,
            price: "10.00",
            in_stock: true,
          })),
          total: 25,
          limit: Number(url.searchParams.get("limit")),
          offset,
        });
      }),
    );
    const { wrapper } = wrapperWith();
    const { result } = renderHook(() => useHistory(4), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.hasNextPage).toBe(true);
    await act(() => result.current.fetchNextPage());
    await waitFor(() => expect(result.current.data?.pages).toHaveLength(2));
    expect(result.current.hasNextPage).toBe(false);
    expect(offsets).toEqual(["0", "20"]);
  });

  it("stays idle when disabled", () => {
    const { wrapper } = wrapperWith();
    const { result } = renderHook(() => useHistory(4, { enabled: false }), { wrapper });
    expect(result.current.fetchStatus).toBe("idle");
  });
});

describe("historyCsvUrl", () => {
  it("builds raw and normalized links, omitting days for full history", () => {
    expect(historyCsvUrl(4, { days: 90, normalized: false })).toBe(
      "/api/v1/products/4/history.csv?days=90",
    );
    expect(historyCsvUrl(4, { days: 30, normalized: true })).toBe(
      "/api/v1/products/4/history.csv?days=30&normalized=true",
    );
    expect(historyCsvUrl(4, { days: null, normalized: false })).toBe(
      "/api/v1/products/4/history.csv",
    );
  });
});

describe("findWatchForProduct", () => {
  const watch = { id: 1, product_id: 4 } as Watch;
  it("distinguishes loading, missing and found", () => {
    expect(findWatchForProduct(undefined, 4)).toBeUndefined();
    expect(findWatchForProduct({ items: [watch] }, 5)).toBeNull();
    expect(findWatchForProduct({ items: [watch] }, 4)).toBe(watch);
  });
});

describe("useCreateWatch", () => {
  it("posts and invalidates watches; 409 surfaces as ApiRequestError", async () => {
    let calls = 0;
    server.use(
      http.post("*/api/v1/watches", async ({ request }) => {
        calls += 1;
        expect(await request.json()).toEqual({
          product_id: 4,
          notify_on_restock: false,
          notify_by_email: false,
        });
        return calls === 1
          ? HttpResponse.json({ id: 9, product_id: 4 }, { status: 201 })
          : HttpResponse.json(
              { detail: "Already watching this product" },
              { status: 409 },
            );
      }),
    );
    const { queryClient, wrapper } = wrapperWith();
    queryClient.setQueryData(watchKeys.list, {
      items: [],
      total: 0,
      limit: 200,
      offset: 0,
    });
    const { result } = renderHook(() => useCreateWatch(), { wrapper });
    await act(() => result.current.mutateAsync({ product_id: 4 }));
    expect(queryClient.getQueryState(watchKeys.list)?.isInvalidated).toBe(true);
    await expect(result.current.mutateAsync({ product_id: 4 })).rejects.toMatchObject({
      status: 409,
    });
  });
});
