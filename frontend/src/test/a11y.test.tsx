import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { Watch, WatchSummary } from "@/api/queries/watches";
import { AppShell } from "@/components/layout/AppShell";
import { note, pageOf } from "@/components/notifications/fixtures";
import { NotificationBell } from "@/components/notifications/NotificationBell";
import { AddProductDialogProvider } from "@/components/products/AddProductDialogProvider";
import { ChangeVariantSheet } from "@/components/variants/ChangeVariantSheet";
import { EditWatchSheet } from "@/components/watches/EditWatchSheet";
import { TooltipProvider } from "@/components/ui/tooltip";
import { LoginPage } from "@/pages/LoginPage";
import { NotificationsPage } from "@/pages/NotificationsPage";
import { UnsubscribePage } from "@/pages/UnsubscribePage";
import { VerifyEmailPage } from "@/pages/VerifyEmailPage";
import { ProductPage } from "@/pages/ProductPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { WatchlistPage } from "@/pages/WatchlistPage";
import { expectNoAxeViolations } from "./axe";
import { server } from "./server";
import { renderWithProviders } from "./utils";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
  Toaster: () => null,
}));

const user = {
  id: 1,
  email: "ada@example.com",
  role: "user",
  created_at: "2026-01-01",
  email_verified: true,
  email_alerts_available: true,
};

function summary(id: number, title: string, over: Partial<WatchSummary> = {}) {
  return {
    id,
    product_id: id + 100,
    product: {
      id: id + 100,
      title,
      url: "u",
      current_price: "39.99",
      in_stock: true,
      image_url: null,
    },
    target_price: "35.00",
    notify_on_restock: true,
    notify_by_email: false,
    webhook_url: null,
    active: true,
    price_alert_active: true,
    created_at: "2026-11-01T00:00:00Z",
    retailer: { id: 1, name: "ShopAlpha", domain: "shopalpha.mock" },
    last_scraped_at: null,
    trend: {
      days: 30,
      points: [
        { date: "2026-10-01", price: 45 },
        { date: "2026-10-02", price: 40 },
      ],
      pct_change: -11.1,
      is_all_time_low: false,
    },
    ...over,
  } as WatchSummary;
}

function serveWatches(items: WatchSummary[]) {
  server.use(
    http.get("*/api/v1/watches/summary", () =>
      HttpResponse.json({ items, total: items.length, limit: 50, offset: 0 }),
    ),
  );
}

function serveNotifications(items = [note(1), note(2, { type: "restock" })]) {
  server.use(
    http.get("*/api/v1/notifications", ({ request }) => {
      const q = new URL(request.url).searchParams;
      const limit = Number(q.get("limit"));
      return HttpResponse.json(pageOf(items.slice(0, limit), items.length, 0, limit));
    }),
  );
}

const PRODUCT = {
  id: 4,
  retailer: { id: 1, name: "ShopAlpha", domain: "shopalpha.mock" },
  url: "http://shopalpha.mock:8080/items/1001",
  title: "Aurora Headphones",
  external_id: "1001",
  current_price: "105.76",
  in_stock: true,
  image_url: "/api/v1/images/tok.en",
  last_scraped_at: "2026-11-27T08:00:00Z",
  created_at: "2026-11-01T00:00:00Z",
};

describe("accessibility (axe)", () => {
  it("Login page", async () => {
    const { container } = renderWithProviders(<LoginPage />, { route: "/login" });
    await expectNoAxeViolations(container);
  });

  it("Login page with validation errors", async () => {
    const { container } = renderWithProviders(<LoginPage />, { route: "/login" });
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByText("Enter your email");
    await expectNoAxeViolations(container);
  });

  it("Register page", async () => {
    const { container } = renderWithProviders(<RegisterPage />, { route: "/register" });
    await expectNoAxeViolations(container);
  });

  it("Verify email page (success)", async () => {
    server.use(
      http.post(
        "*/api/v1/auth/verify-email",
        () => new HttpResponse(null, { status: 204 }),
      ),
    );
    const { container } = renderWithProviders(<VerifyEmailPage />, {
      route: "/verify-email?token=t",
    });
    await screen.findByRole("heading", { name: "Email verified" });
    await expectNoAxeViolations(container);
  });

  it("Verify email page (invalid link)", async () => {
    const { container } = renderWithProviders(<VerifyEmailPage />, {
      route: "/verify-email",
    });
    await screen.findByRole("alert");
    await expectNoAxeViolations(container);
  });

  it("Unsubscribe page", async () => {
    const { container } = renderWithProviders(<UnsubscribePage />, {
      route: "/unsubscribe?token=t",
    });
    await screen.findByRole("button", { name: "Stop email alerts" });
    await expectNoAxeViolations(container);
  });

  it("Watchlist with rows", async () => {
    serveNotifications();
    serveWatches([
      summary(1, "Acme Kettle"),
      summary(2, "Bright Lamp", { active: false }),
    ]);
    const { container } = renderWithProviders(
      <TooltipProvider>
        <AddProductDialogProvider>
          <WatchlistPage />
        </AddProductDialogProvider>
      </TooltipProvider>,
    );
    await within(await screen.findByRole("table")).findByText("Acme Kettle");
    await screen.findByRole("region", { name: "Unread alerts" });
    await expectNoAxeViolations(container);
  });

  it("Watchlist empty state", async () => {
    serveWatches([]);
    const { container } = renderWithProviders(
      <AddProductDialogProvider>
        <WatchlistPage />
      </AddProductDialogProvider>,
    );
    await screen.findByText(/not watching anything yet/);
    await expectNoAxeViolations(container);
  });

  it("Product page with chart", async () => {
    server.use(
      http.get("*/api/v1/products/4", () => HttpResponse.json(PRODUCT)),
      http.get("*/api/v1/products/4/trends", () =>
        HttpResponse.json({
          product_id: 4,
          days: 90,
          include_outliers: false,
          series: [
            { date: "2026-11-25", price: 120, ma_7: 120, ma_30: 120, in_stock: true },
            { date: "2026-11-27", price: 105.76, ma_7: 113, ma_30: 113, in_stock: true },
          ],
          stats: {
            current: 105.76,
            min: 105.76,
            max: 120,
            mean: 113,
            pct_change: -11.9,
            is_all_time_low: true,
            vs_30d_avg_pct: -7.1,
          },
        }),
      ),
      http.get("*/api/v1/watches", () =>
        HttpResponse.json({
          items: [
            {
              id: 5,
              product_id: 4,
              target_price: "110.00",
              notify_on_restock: true,
              notify_by_email: false,
              webhook_url: null,
              active: true,
              price_alert_active: true,
              created_at: "2026-11-01T00:00:00Z",
            },
          ],
          total: 1,
          limit: 200,
          offset: 0,
        }),
      ),
    );
    const { container } = renderWithProviders(
      <TooltipProvider>
        <Routes>
          <Route path="/products/:productId" element={<ProductPage />} />
        </Routes>
      </TooltipProvider>,
      { route: "/products/4" },
    );
    await screen.findByRole("figure", { name: "Price history chart" });
    await expectNoAxeViolations(container);
  });

  it("Notifications inbox with items", async () => {
    serveNotifications();
    const { container } = renderWithProviders(
      <TooltipProvider>
        <NotificationsPage />
      </TooltipProvider>,
      { route: "/notifications" },
    );
    await screen.findAllByRole("listitem");
    await expectNoAxeViolations(container);
  });

  it("Notifications inbox empty", async () => {
    const { container } = renderWithProviders(
      <TooltipProvider>
        <NotificationsPage />
      </TooltipProvider>,
      { route: "/notifications" },
    );
    await screen.findByText(/No alerts yet/);
    await expectNoAxeViolations(container);
  });

  it("EditWatchSheet open", async () => {
    renderWithProviders(
      <EditWatchSheet
        open
        onOpenChange={() => {}}
        productTitle="Acme Kettle"
        productId={3}
        watch={
          {
            id: 7,
            product_id: 3,
            target_price: "35.00",
            notify_on_restock: false,
            notify_by_email: false,
            webhook_url: null,
            active: true,
          } as Watch
        }
      />,
    );
    const dialog = await screen.findByRole("dialog");
    await expectNoAxeViolations(dialog);
  });

  it("EditWatchSheet open with unverified email", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ ...user, email_verified: false }),
      ),
    );
    renderWithProviders(
      <EditWatchSheet
        open
        onOpenChange={() => {}}
        productTitle="Acme Kettle"
        productId={3}
        watch={null}
      />,
    );
    const dialog = await screen.findByRole("dialog");
    await screen.findByRole("button", { name: "Send verification email" });
    await expectNoAxeViolations(dialog);
  });

  it("ChangeVariantSheet open", async () => {
    server.use(
      http.get("*/api/v1/products/5/variants", () =>
        HttpResponse.json({
          product_id: 5,
          title: "Basecamp Tent",
          currency: "USD",
          current_variant_id: "1",
          options: [
            { name: "Size", values: ["2-Person", "4-Person"] },
            { name: "Color", values: ["Olive", "Sand"] },
          ],
          variants: [
            {
              id: "1",
              title: "2-Person / Olive",
              options: ["2-Person", "Olive"],
              price: "199.00",
              in_stock: true,
            },
            {
              id: "2",
              title: "2-Person / Sand",
              options: ["2-Person", "Sand"],
              price: "209.00",
              in_stock: false,
            },
            {
              id: "3",
              title: "4-Person / Olive",
              options: ["4-Person", "Olive"],
              price: "299.00",
              in_stock: true,
            },
          ],
        }),
      ),
    );
    renderWithProviders(
      <ChangeVariantSheet
        open
        onOpenChange={() => {}}
        watchId={9}
        productId={5}
        productTitle="Basecamp Tent"
      />,
    );
    const dialog = await screen.findByRole("dialog");
    await screen.findByRole("radio", { name: "2-Person" });
    await expectNoAxeViolations(dialog);
  });

  it("AddProductDialog open", async () => {
    renderWithProviders(
      <AddProductDialogProvider>
        <OpenAdd />
      </AddProductDialogProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "open" }));
    const dialog = await screen.findByRole("dialog", { name: "Add a product" });
    await expectNoAxeViolations(dialog);
  });

  it("AddProductDialog browse grid", async () => {
    const base = {
      image_url: null,
      price_max: null,
      currency: "USD",
      in_stock: true,
      variants: null,
      watching: false,
      product_id: null,
    };
    server.use(
      http.post("*/api/v1/discover", () =>
        HttpResponse.json({
          discovery_id: "d1",
          source_url: "https://shopalpha.mock/catalog",
          domain: "shopalpha.mock",
          strategy: "structured_data",
          total_found: 4,
          truncated: false,
          expires_at: "2030-01-01T00:00:00Z",
          items: [
            {
              ...base,
              key: "i0",
              url: "https://s.mock/0",
              title: "Plain",
              price: "9.00",
            },
            {
              ...base,
              key: "i1",
              url: "https://s.mock/1",
              title: "Shirt",
              price: "5.00",
              price_max: "9.00",
              variants: [{ id: "a", title: "Small", price: "5.00", in_stock: true }],
            },
            {
              ...base,
              key: "i2",
              url: "https://s.mock/2",
              title: "Owned",
              price: "3.00",
              watching: true,
              product_id: 5,
            },
            {
              ...base,
              key: "i3",
              url: "https://s.mock/3",
              title: "Mystery",
              price: null,
            },
          ],
        }),
      ),
    );
    renderWithProviders(
      <AddProductDialogProvider>
        <OpenAdd />
      </AddProductDialogProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "open" }));
    await screen.findByRole("dialog", { name: "Add a product" });
    await userEvent.click(screen.getByRole("tab", { name: "Browse a website" }));
    await userEvent.type(screen.getByLabelText("Store page"), "shopalpha.mock/catalog");
    await userEvent.click(screen.getByRole("button", { name: "Find products" }));
    await screen.findByTestId("discovery-grid");
    await expectNoAxeViolations(screen.getByRole("dialog"));
  });

  it("Add product dialog, Browse tab with the suggestions listbox open", async () => {
    server.use(
      http.get("*/api/v1/discover/suggest", () =>
        HttpResponse.json({
          provider: "logodev",
          suggestions: [
            {
              name: "Shop Alpha",
              domain: "shopalpha.mock",
              url: "http://shopalpha.mock:8080/",
              logo_url: null,
              region: "CA",
              source: "known",
            },
            {
              name: "Shop Beta",
              domain: "shopbeta.com",
              url: "https://shopbeta.com/",
              logo_url: null,
              region: null,
              source: "external",
            },
          ],
        }),
      ),
    );
    renderWithProviders(
      <AddProductDialogProvider>
        <OpenAdd />
      </AddProductDialogProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "open" }));
    await screen.findByRole("dialog", { name: "Add a product" });
    await userEvent.click(screen.getByRole("tab", { name: "Browse a website" }));
    await userEvent.type(screen.getByRole("combobox"), "shop");
    await userEvent.keyboard("{ArrowDown}");
    await screen.findAllByRole("option");
    await expectNoAxeViolations(screen.getByRole("dialog"));
  });

  it("Notification bell popover open", async () => {
    serveNotifications();
    const { container } = renderWithProviders(<NotificationBell />);
    await userEvent.click(
      await screen.findByRole("button", { name: /Alerts, 2 unread/ }),
    );
    const popover = await screen.findByRole("dialog");
    await within(popover).findAllByRole("listitem");
    await expectNoAxeViolations(popover);
    await expectNoAxeViolations(container);
  });

  it("AppShell", async () => {
    serveNotifications();
    server.use(http.get("*/api/v1/auth/me", () => HttpResponse.json(user)));
    const { container } = renderWithProviders(
      <TooltipProvider>
        <AddProductDialogProvider>
          <Routes>
            <Route element={<AppShell />}>
              <Route index element={<h1>Home</h1>} />
            </Route>
          </Routes>
        </AddProductDialogProvider>
      </TooltipProvider>,
    );
    await screen.findByText("ada@example.com");
    await waitFor(() => expect(screen.getByRole("main")).toBeInTheDocument());
    await expectNoAxeViolations(container);
  });
});

import { useAddProductDialog } from "@/components/products/add-product-context";
function OpenAdd() {
  const { open } = useAddProductDialog();
  return <button onClick={open}>open</button>;
}
