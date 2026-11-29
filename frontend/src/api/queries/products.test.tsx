import { QueryClientProvider } from "@tanstack/react-query";
import { renderHook } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { NETWORK_ERROR_MESSAGE } from "@/api/errors";
import { server } from "@/test/server";
import { createTestQueryClient } from "@/test/utils";
import { productKeys, useAddProduct, type ProductWithWatch } from "./products";
import { watchKeys } from "./watches";

const PRODUCT: ProductWithWatch = {
  id: 4,
  retailer: { id: 1, name: "ShopAlpha", domain: "shopalpha.mock" },
  url: "http://shopalpha.mock/items/1001",
  title: "Aurora Headphones",
  external_id: "1001",
  currency: "USD",
  current_price: "105.76",
  in_stock: true,
  image_url: "/api/v1/images/tok.en",
  scrape_status: "ok",
  scrape_error_code: null,
  scrape_error: null,
  next_scrape_at: null,
  supports_variants: false,
  last_scraped_at: "2026-11-27T08:00:00Z",
  created_at: "2026-11-27T08:00:00Z",
  watch: { id: 5, target_price: null, notify_on_restock: false, active: true },
};

function setup() {
  const queryClient = createTestQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { queryClient, wrapper, ...renderHook(() => useAddProduct(), { wrapper }) };
}

describe("useAddProduct", () => {
  it.each([
    [201, true],
    [200, false],
  ])(
    "status %i → created=%s, caches the product, invalidates watches",
    async (status, created) => {
      let body: unknown;
      server.use(
        http.post("*/api/v1/products", async ({ request }) => {
          body = await request.json();
          return HttpResponse.json(PRODUCT, { status });
        }),
      );
      const { result, queryClient } = setup();
      queryClient.setQueryData(watchKeys.list, {
        items: [],
        total: 0,
        limit: 200,
        offset: 0,
      });
      const res = await result.current.mutateAsync(PRODUCT.url);
      expect(body).toEqual({ url: PRODUCT.url });
      expect(res).toEqual({ product: PRODUCT, created });
      expect(queryClient.getQueryData(productKeys.detail(4))).toEqual(PRODUCT);
      expect(queryClient.getQueryState(watchKeys.list)?.isInvalidated).toBe(true);
    },
  );

  it("rejects with the API detail on 400", async () => {
    server.use(
      http.post("*/api/v1/products", () =>
        HttpResponse.json(
          { detail: "No active retailer for example.com" },
          { status: 400 },
        ),
      ),
    );
    const { result } = setup();
    await expect(
      result.current.mutateAsync("https://example.com/x"),
    ).rejects.toMatchObject({
      status: 400,
      message: "No active retailer for example.com",
    });
  });

  it("maps network failures to status 0", async () => {
    server.use(http.post("*/api/v1/products", () => HttpResponse.error()));
    const { result } = setup();
    await expect(
      result.current.mutateAsync("https://shopalpha.mock/x"),
    ).rejects.toMatchObject({
      status: 0,
      message: NETWORK_ERROR_MESSAGE,
    });
  });
});
