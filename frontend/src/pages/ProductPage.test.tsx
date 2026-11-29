import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { describe, expect, it } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { ProductPage } from "./ProductPage";

const PRODUCT = {
  id: 4,
  retailer: { id: 1, name: "ShopAlpha", domain: "shopalpha.mock" },
  url: "http://shopalpha.mock:8080/items/1001",
  title: "Aurora Headphones",
  external_id: "1001",
  current_price: "105.76",
  in_stock: true,
  last_scraped_at: "2026-11-27T08:00:00Z",
  created_at: "2026-11-01T00:00:00Z",
};

const SERIES = [
  { date: "2026-11-25", price: 120, ma_7: 120, ma_30: 120, in_stock: true },
  { date: "2026-11-26", price: 115.89, ma_7: 118, ma_30: 118, in_stock: false },
  { date: "2026-11-27", price: 105.76, ma_7: 113.9, ma_30: 113.9, in_stock: true },
];

const STATS = {
  current: 105.76,
  min: 105.76,
  max: 120,
  mean: 113.88,
  pct_change: -11.9,
  is_all_time_low: true,
  vs_30d_avg_pct: -7.1,
};

function watchItem(overrides = {}) {
  return {
    id: 5,
    product_id: 4,
    product: {
      id: 4,
      title: PRODUCT.title,
      url: PRODUCT.url,
      current_price: "105.76",
      in_stock: true,
    },
    target_price: "110.00",
    notify_on_restock: true,
    notify_by_email: false,
    webhook_url: null,
    active: true,
    price_alert_active: true,
    created_at: "2026-11-01T00:00:00Z",
    ...overrides,
  };
}

function api({
  product = PRODUCT as object,
  productStatus = 200,
  watches = [watchItem()],
  trendDays = [] as string[],
} = {}) {
  server.use(
    http.get("*/api/v1/products/4", () =>
      HttpResponse.json(product, { status: productStatus }),
    ),
    http.get("*/api/v1/products/4/trends", ({ request }) => {
      const days = new URL(request.url).searchParams.get("days")!;
      trendDays.push(days);
      return HttpResponse.json({
        product_id: 4,
        days: Number(days),
        include_outliers: false,
        series: SERIES,
        stats: STATS,
      });
    }),
    http.get("*/api/v1/watches", () =>
      HttpResponse.json({ items: watches, total: watches.length, limit: 200, offset: 0 }),
    ),
  );
  return { trendDays };
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname + location.search}</output>;
}

function renderPage(route = "/products/4") {
  return renderWithProviders(
    <TooltipProvider>
      <Routes>
        <Route
          path="/products/:productId"
          element={
            <>
              <ProductPage />
              <LocationProbe />
            </>
          }
        />
        <Route path="/" element={<p>Watchlist home</p>} />
      </Routes>
    </TooltipProvider>,
    { route },
  );
}

describe("ProductPage", () => {
  it("renders header, chart, stats, actions and CSV links for the default 90D range", async () => {
    const { trendDays } = api();
    renderPage();
    expect(
      await screen.findByRole("heading", { level: 1, name: PRODUCT.title }),
    ).toBeInTheDocument();
    expect(screen.getByText("All-time low")).toBeInTheDocument();
    expect(
      await screen.findByRole("figure", { name: "Price history chart" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Price over the last 90 days/)).toBeInTheDocument();
    // Watch badge + the chart's target-line label.
    expect(screen.getAllByText("Target $110.00")).toHaveLength(2);
    expect(screen.getByRole("tab", { name: "90D" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(trendDays).toEqual(["90"]);
    expect(screen.getByRole("button", { name: /recent scrapes/i })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });

  it("switches range via the tabs, updating ?range and the trends request", async () => {
    const { trendDays } = api();
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole("figure", { name: "Price history chart" });
    await user.click(screen.getByRole("tab", { name: "30D" }));
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("?range=30d"),
    );
    await waitFor(() => expect(trendDays).toEqual(["90", "30"]));
    await user.click(screen.getByRole("tab", { name: "90D" }));
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(/^\/products\/4$/),
    );
  });

  it("reads the range from the URL and uses the API maximum for All", async () => {
    const { trendDays } = api();
    renderPage("/products/4?range=all");
    await screen.findByRole("figure", { name: "Price history chart" });
    expect(trendDays).toEqual(["3650"]);
    expect(screen.getByText(/over all recorded history/)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /download csv/i }));
    const raw = await screen.findByRole("menuitem", { name: /raw snapshots/i });
    expect(raw).toHaveAttribute("href", "/api/v1/products/4/history.csv");
  });

  it("offers to watch the product when the user has no watch", async () => {
    api({ watches: [] });
    renderPage();
    expect(
      await screen.findByRole("button", { name: /watch this product/i }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Target \$/)).not.toBeInTheDocument();
  });

  it("creates a watch through the sheet and switches to the watched state", async () => {
    let watches: ReturnType<typeof watchItem>[] = [];
    let body: unknown;
    api();
    server.use(
      http.get("*/api/v1/watches", () =>
        HttpResponse.json({
          items: watches,
          total: watches.length,
          limit: 200,
          offset: 0,
        }),
      ),
      http.post("*/api/v1/watches", async ({ request }) => {
        body = await request.json();
        watches = [watchItem({ target_price: "99.00", notify_on_restock: false })];
        return HttpResponse.json(watches[0], { status: 201 });
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: /watch this product/i }));
    const sheet = await screen.findByRole("dialog", { name: "Watch this product" });
    await user.type(within(sheet).getByLabelText("Target price"), "99");
    await user.click(within(sheet).getByRole("button", { name: "Start watching" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Watch this product" })).toBeNull(),
    );
    expect(body).toMatchObject({ product_id: 4, target_price: "99.00" });
    expect(
      await screen.findByRole("button", { name: /edit watch/i }),
    ).toBeInTheDocument();
  });

  it("edits the existing watch, sending only changed fields", async () => {
    let patch: unknown;
    api();
    server.use(
      http.patch("*/api/v1/watches/5", async ({ request }) => {
        patch = await request.json();
        return HttpResponse.json(watchItem({ target_price: "100.00" }));
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: /edit watch/i }));
    const sheet = await screen.findByRole("dialog", { name: "Edit watch" });
    const target = within(sheet).getByLabelText("Target price");
    expect(target).toHaveValue("110.00");
    await user.clear(target);
    await user.type(target, "100");
    await user.click(within(sheet).getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(patch).toEqual({ target_price: "100.00" }));
  });

  it("navigates home after deleting the watch from the sheet", async () => {
    api();
    server.use(
      http.delete("*/api/v1/watches/5", () => new HttpResponse(null, { status: 204 })),
    );
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: /edit watch/i }));
    const sheet = await screen.findByRole("dialog", { name: "Edit watch" });
    await user.click(within(sheet).getByRole("button", { name: "Stop watching" }));
    const confirm = await screen.findByRole("alertdialog");
    await user.click(within(confirm).getByRole("button", { name: "Stop watching" }));
    expect(await screen.findByText("Watchlist home")).toBeInTheDocument();
  });

  it("shows the not-found state for a 404 and for an invalid id", async () => {
    api({ product: { detail: "Product not found" }, productStatus: 404 });
    renderPage();
    expect(
      await screen.findByRole("heading", { name: "Product not found" }),
    ).toBeInTheDocument();
    await userEvent
      .setup()
      .click(screen.getByRole("link", { name: /back to watchlist/i }));
    expect(await screen.findByText("Watchlist home")).toBeInTheDocument();
  });

  it("treats a non-numeric id as not found without calling the API", async () => {
    api();
    renderPage("/products/abc");
    expect(
      await screen.findByRole("heading", { name: "Product not found" }),
    ).toBeInTheDocument();
  });

  it("shows an error card with retry when the product request fails", async () => {
    let calls = 0;
    api();
    server.use(
      http.get("*/api/v1/products/4", () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json(PRODUCT);
      }),
    );
    renderPage();
    const alert = await screen.findByRole("alert");
    await userEvent.setup().click(within(alert).getByRole("button", { name: "Retry" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: PRODUCT.title }),
    ).toBeInTheDocument();
  });

  it("shows an error card for the chart when trends fail", async () => {
    api();
    server.use(
      http.get("*/api/v1/products/4/trends", () =>
        HttpResponse.json({ detail: "analytics down" }, { status: 500 }),
      ),
    );
    renderPage();
    expect(await screen.findByText("analytics down")).toBeInTheDocument();
  });
});

describe("ProductPage variants", () => {
  const VARIANTS = {
    product_id: 4,
    title: "Aurora Headphones",
    currency: "USD",
    current_variant_id: "1",
    options: [{ name: "Color", values: ["Black", "White"] }],
    variants: [
      { id: "1", title: "Black", options: ["Black"], price: "105.76", in_stock: true },
      { id: "2", title: "White", options: ["White"], price: "109.00", in_stock: true },
    ],
  };

  it("hides the button without supports_variants or without a watch", async () => {
    api({ product: { ...PRODUCT, supports_variants: false } });
    const { unmount } = renderPage();
    await screen.findByRole("button", { name: "Edit watch" });
    expect(screen.queryByRole("button", { name: /variant/i })).not.toBeInTheDocument();
    unmount();
    api({ product: { ...PRODUCT, supports_variants: true }, watches: [] });
    renderPage();
    await screen.findByRole("button", { name: "Watch this product" });
    expect(screen.queryByRole("button", { name: /variant/i })).not.toBeInTheDocument();
  });

  it("labels the button Pick a variant for variant_required", async () => {
    api({
      product: {
        ...PRODUCT,
        supports_variants: true,
        scrape_status: "parse_failed",
        scrape_error_code: "variant_required",
      },
    });
    renderPage();
    expect(
      await screen.findByRole("button", { name: "Pick a variant" }),
    ).toBeInTheDocument();
  });

  it("changes variant and navigates (replace) to the new product", async () => {
    api({ product: { ...PRODUCT, supports_variants: true } });
    server.use(
      http.get("*/api/v1/products/4/variants", () => HttpResponse.json(VARIANTS)),
      http.post("*/api/v1/watches/5/variant", () =>
        HttpResponse.json({ ...PRODUCT, id: 8, supports_variants: true }),
      ),
      http.get("*/api/v1/products/8", () =>
        HttpResponse.json({ ...PRODUCT, id: 8, supports_variants: true }),
      ),
      http.get("*/api/v1/products/8/trends", () =>
        HttpResponse.json({
          product_id: 8,
          days: 90,
          include_outliers: false,
          series: SERIES,
          stats: STATS,
        }),
      ),
    );
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Change variant" }));
    await user.click(await screen.findByRole("radio", { name: "White" }));
    await user.click(screen.getByRole("button", { name: "Track this variant" }));
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/products/8"),
    );
  });
});
