import { act, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { emailSchema } from "@/auth/emailSchema";
import { AppShell } from "@/components/layout/AppShell";
import { note, pageOf } from "@/components/notifications/fixtures";
import { NotificationBell } from "@/components/notifications/NotificationBell";
import { AddProductDialogContext } from "@/components/products/add-product-context";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { NotificationsPage } from "@/pages/NotificationsPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { WatchlistPage } from "@/pages/WatchlistPage";
import { server } from "./server";
import { renderWithProviders } from "./utils";

vi.mock("sonner", () => ({
  toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }),
  Toaster: () => null,
}));

function Where() {
  const l = useLocation();
  return <div data-testid="where">{l.pathname + l.search}</div>;
}

describe("useDocumentTitle and page titles", () => {
  it("formats the title", () => {
    renderHook(() => useDocumentTitle("Watchlist"));
    expect(document.title).toBe("Watchlist · PriceWatch");
  });

  it("is set by pages", () => {
    renderWithProviders(<LoginPage />);
    expect(document.title).toBe("Log in · PriceWatch");
    renderWithProviders(<RegisterPage />);
    expect(document.title).toBe("Create account · PriceWatch");
    renderWithProviders(<NotFoundPage />);
    expect(document.title).toBe("Page not found · PriceWatch");
  });
});

describe("emailSchema", () => {
  it.each(["a@b.c", "first+tag@example.museum", "x@y.co.uk"])("accepts %s", (v) => {
    expect(emailSchema.safeParse(v).success).toBe(true);
  });
  it.each(["", "nope", "a@b", "a b@c.d", "@x.y"])("rejects %j", (v) => {
    expect(emailSchema.safeParse(v).success).toBe(false);
  });
});

describe("AppShell skip link", () => {
  it("is the first focusable element and focuses main", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ id: 1, email: "a@b.co", role: "user", created_at: "x" }),
      ),
    );
    renderWithProviders(
      <TooltipProvider>
        <AddProductDialogContext.Provider value={{ open: vi.fn() }}>
          <Routes>
            <Route element={<AppShell />}>
              <Route index element={<h1>Home</h1>} />
            </Route>
          </Routes>
        </AddProductDialogContext.Provider>
      </TooltipProvider>,
    );
    const user = userEvent.setup();
    await user.tab();
    const skip = screen.getByRole("link", { name: "Skip to content" });
    expect(skip).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("main")).toHaveFocus();
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
  });
});

describe("NotificationBell live region", () => {
  it("announces count changes but not the initial load", async () => {
    let total = 2;
    server.use(
      http.get("*/api/v1/notifications", ({ request }) => {
        const limit = Number(new URL(request.url).searchParams.get("limit"));
        const items = Array.from({ length: total }, (_, i) => note(i + 1));
        return HttpResponse.json(pageOf(items.slice(0, limit), total, 0, limit));
      }),
    );
    const { queryClient } = renderWithProviders(<NotificationBell />);
    await screen.findByRole("button", { name: "Alerts, 2 unread" });
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    total = 3;
    await act(() => queryClient.invalidateQueries());
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("3 unread alerts"),
    );
    expect(screen.getByRole("status")).toHaveAttribute("aria-live", "polite");
  });
});

describe("pagination clamping", () => {
  it("watchlist steps back to page 1 when past the end", async () => {
    server.use(
      http.get("*/api/v1/watches/summary", ({ request }) => {
        const offset = Number(new URL(request.url).searchParams.get("offset"));
        return HttpResponse.json({ items: [], total: 50, limit: 50, offset });
      }),
    );
    renderWithProviders(
      <AddProductDialogContext.Provider value={{ open: vi.fn() }}>
        <WatchlistPage />
        <Where />
      </AddProductDialogContext.Provider>,
      { route: "/?page=2" },
    );
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/"));
  });

  it("watchlist with zero total drops the page param", async () => {
    server.use(
      http.get("*/api/v1/watches/summary", () =>
        HttpResponse.json({ items: [], total: 0, limit: 50, offset: 50 }),
      ),
    );
    renderWithProviders(
      <AddProductDialogContext.Provider value={{ open: vi.fn() }}>
        <WatchlistPage />
        <Where />
      </AddProductDialogContext.Provider>,
      { route: "/?page=3" },
    );
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/"));
    await screen.findByText(/not watching anything yet/);
  });

  it("inbox steps back when the page is past the end", async () => {
    server.use(
      http.get("*/api/v1/notifications", ({ request }) => {
        const q = new URL(request.url).searchParams;
        return HttpResponse.json(
          pageOf([], 20, Number(q.get("offset")), Number(q.get("limit"))),
        );
      }),
    );
    renderWithProviders(
      <TooltipProvider>
        <NotificationsPage />
        <Where />
      </TooltipProvider>,
      { route: "/notifications?tab=all&page=2" },
    );
    await waitFor(() =>
      expect(screen.getByTestId("where").textContent).toBe("/notifications?tab=all"),
    );
  });
});
