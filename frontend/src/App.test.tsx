import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { api } from "@/api/client";
import { routes } from "@/router";
import { server } from "@/test/server";
import { createTestQueryClient } from "@/test/utils";

const USER = {
  id: 1,
  email: "ada@example.com",
  role: "user",
  created_at: "2026-11-01T00:00:00Z",
  email_verified: true,
  email_alerts_available: true,
};

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const queryClient = createTestQueryClient();
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { router, queryClient };
}

function signedIn() {
  server.use(
    http.get("*/api/v1/auth/me", () => HttpResponse.json(USER)),
    http.get("*/api/v1/watches/summary", () =>
      HttpResponse.json({ items: [], total: 0, limit: 50, offset: 0 }),
    ),
  );
}

function signedOut() {
  server.use(
    http.get("*/api/v1/auth/me", () =>
      HttpResponse.json({ detail: "Could not validate credentials" }, { status: 401 }),
    ),
  );
}

// Routes are lazy; compile the page modules once up front so the first test's
// findBy* timeouts measure routing, not Vite's cold transform of the page chunks.
beforeAll(async () => {
  await Promise.all([
    import("@/pages/LoginPage"),
    import("@/pages/RegisterPage"),
    import("@/pages/WatchlistPage"),
    import("@/pages/ProductPage"),
    import("@/pages/NotificationsPage"),
    import("@/pages/NotFoundPage"),
    import("@/pages/VerifyEmailPage"),
    import("@/pages/UnsubscribePage"),
    import("@/components/products/AddProductDialog"),
  ]);
}, 30_000);

afterEach(() => {
  document.cookie = "pw_csrf=; max-age=0; path=/";
});

describe("routing", () => {
  it.each([
    ["/verify-email", /could not verify/i],
    ["/unsubscribe", /could not unsubscribe/i],
  ])(
    "serves %s without a session and keeps signed-in users there",
    async (path, heading) => {
      signedOut();
      const { router, queryClient } = renderAt(path);
      expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
      expect(router.state.location.pathname).toBe(path);
      queryClient.clear();
      signedIn();
      const second = renderAt(path);
      expect(await screen.findAllByRole("heading", { name: heading })).not.toHaveLength(
        0,
      );
      expect(second.router.state.location.pathname).toBe(path);
    },
  );

  it("redirects a signed-out visitor from a protected page to login with next", async () => {
    signedOut();
    const { router } = renderAt("/products/7?range=30d");
    expect(
      await screen.findByRole("heading", { name: /log in|sign in/i }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
    expect(new URLSearchParams(router.state.location.search).get("next")).toBe(
      "/products/7?range=30d",
    );
  });

  it("shows the app shell for a signed-in user", async () => {
    signedIn();
    renderAt("/");
    expect(await screen.findByRole("navigation", { name: "Main" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Watchlist" })).toBeInTheDocument();
  });

  it("sends a signed-in user away from /login to the safe next path", async () => {
    signedIn();
    const { router } = renderAt("/login?next=%2Fnotifications");
    await waitFor(() => expect(router.state.location.pathname).toBe("/notifications"));
    expect(await screen.findByRole("heading", { name: "Alerts" })).toBeInTheDocument();
  });

  it("renders the 404 page for unknown paths", async () => {
    signedOut();
    renderAt("/no/such/page");
    expect(await screen.findByText(/page not found/i)).toBeInTheDocument();
  });

  it("logs in and lands on the requested page", async () => {
    let loggedIn = false;
    server.use(
      http.get("*/api/v1/auth/me", () =>
        loggedIn
          ? HttpResponse.json(USER)
          : HttpResponse.json({ detail: "nope" }, { status: 401 }),
      ),
      http.post("*/api/v1/auth/login", () => {
        loggedIn = true;
        return HttpResponse.json({ access_token: "t", token_type: "bearer" });
      }),
    );
    const user = userEvent.setup();
    const { router } = renderAt("/notifications");
    await user.type(await screen.findByLabelText(/email/i), USER.email);
    await user.type(screen.getByLabelText(/^password/i), "correct-horse");
    await user.click(screen.getByRole("button", { name: /log in|sign in/i }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/notifications"));
    expect(await screen.findByRole("heading", { name: "Alerts" })).toBeInTheDocument();
  });

  it("logs out with the CSRF header and returns to /login", async () => {
    signedIn();
    document.cookie = "pw_csrf=csrf-123; path=/";
    let csrfHeader: string | null = null;
    server.use(
      http.post("*/api/v1/auth/logout", ({ request }) => {
        csrfHeader = request.headers.get("X-CSRF-Token");
        signedOut();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    const { router } = renderAt("/");
    await screen.findByRole("navigation", { name: "Main" });
    await user.click(screen.getByRole("button", { name: "Log out" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
    expect(csrfHeader).toBe("csrf-123");
  });

  it("redirects to login when an API call returns 401 mid-session", async () => {
    signedIn();
    server.use(
      http.get("*/api/v1/watches", () =>
        HttpResponse.json({ detail: "expired" }, { status: 401 }),
      ),
    );
    const { router } = renderAt("/notifications");
    await screen.findByRole("navigation", { name: "Main" });
    signedOut();
    await api.GET("/api/v1/watches");
    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
    expect(new URLSearchParams(router.state.location.search).get("next")).toBe(
      "/notifications",
    );
  });
});

describe("App", () => {
  it("mounts the real router and providers", async () => {
    signedOut();
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    window.history.pushState({}, "", "/login");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: /log in|sign in/i }),
    ).toBeInTheDocument();
  });
});

describe("watchlist and add product (integration)", () => {
  const SUMMARY_ITEM = {
    id: 5,
    product_id: 4,
    product: {
      id: 4,
      title: "Aurora Headphones",
      url: "http://shopalpha.mock/items/1001",
      current_price: "105.76",
      in_stock: true,
      image_url: "/api/v1/images/tok.en",
    },
    target_price: "99.00",
    notify_on_restock: true,
    webhook_url: null,
    active: true,
    price_alert_active: false,
    created_at: "2026-11-01T00:00:00Z",
    retailer: { id: 1, name: "ShopAlpha", domain: "shopalpha.mock" },
    last_scraped_at: "2026-11-27T08:00:00Z",
    trend: {
      days: 30,
      points: [
        { date: "2026-11-26", price: 115.89 },
        { date: "2026-11-27", price: 105.76 },
      ],
      pct_change: -8.7,
      is_all_time_low: true,
    },
  };

  it("shows watchlist rows inside the shell", async () => {
    signedIn();
    server.use(
      http.get("*/api/v1/watches/summary", () =>
        HttpResponse.json({ items: [SUMMARY_ITEM], total: 1, limit: 50, offset: 0 }),
      ),
    );
    renderAt("/");
    expect(
      (await screen.findAllByRole("link", { name: "Aurora Headphones" })).length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByRole("img", { name: /30-day trend: down 8\.7%/ }).length,
    ).toBeGreaterThan(0);
  });

  it("adds a product from the top bar and lands on its page", async () => {
    signedIn();
    server.use(
      http.get("*/api/v1/watches/summary", () =>
        HttpResponse.json({ items: [], total: 0, limit: 50, offset: 0 }),
      ),
      http.post("*/api/v1/products", () =>
        HttpResponse.json(
          {
            id: 4,
            retailer: SUMMARY_ITEM.retailer,
            url: SUMMARY_ITEM.product.url,
            title: "Aurora Headphones",
            external_id: "1001",
            current_price: "105.76",
            in_stock: true,
            image_url: null,
            last_scraped_at: "2026-11-27T08:00:00Z",
            created_at: "2026-11-27T08:00:00Z",
            watch: { id: 5, target_price: null, notify_on_restock: false, active: true },
          },
          { status: 201 },
        ),
      ),
    );
    const user = userEvent.setup();
    const { router } = renderAt("/");
    await screen.findByRole("navigation", { name: "Main" });
    const [topBarButton] = screen.getAllByRole("button", { name: "Add product" });
    await user.click(topBarButton);
    const dialog = await screen.findByRole("dialog");
    await user.type(
      within(dialog).getByLabelText("Product URL"),
      SUMMARY_ITEM.product.url,
    );
    await user.click(within(dialog).getByRole("button", { name: /add|watch|track/i }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/products/4"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});
