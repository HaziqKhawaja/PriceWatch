import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { WatchSummary } from "@/api/queries/watches";
import { AddProductDialogContext } from "@/components/products/add-product-context";
import {
  emptyNotificationsHandler,
  note,
  pageOf,
} from "@/components/notifications/fixtures";
import { TooltipProvider } from "@/components/ui/tooltip";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { WatchlistPage } from "./WatchlistPage";

const toastMock = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("sonner", () => ({ toast: toastMock, Toaster: () => null }));

const OK_SCRAPE = {
  scrape_status: "ok",
  scrape_error_code: null,
  scrape_error: null,
  next_scrape_at: null,
  supports_variants: false,
} as const;

function watch(
  id: number,
  title: string,
  over: Partial<WatchSummary> = {},
): WatchSummary {
  return {
    id,
    product_id: id + 100,
    product: {
      id: id + 100,
      title,
      url: "u",
      currency: "USD",
      current_price: "39.99",
      in_stock: true,
      image_url: "/api/v1/images/tok.en",
      ...OK_SCRAPE,
    },
    target_price: "35.00",
    notify_on_restock: false,
    notify_by_email: false,
    webhook_url: null,
    active: true,
    price_alert_active: false,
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
  };
}

const kettle = watch(1, "Acme Kettle", {
  price_alert_active: true,
  notify_on_restock: true,
});
const lamp = watch(2, "Bright Lamp", {
  active: false,
  product: {
    id: 102,
    title: "Bright Lamp",
    url: "u",
    currency: "USD",
    current_price: null,
    in_stock: null,
    image_url: null,
    ...OK_SCRAPE,
  },
  trend: { days: 30, points: [], pct_change: null, is_all_time_low: null },
});
const chair = watch(3, "Cozy Chair", {
  product: {
    id: 103,
    title: "Cozy Chair",
    url: "u",
    currency: "USD",
    current_price: "100.00",
    in_stock: false,
    image_url: null,
    ...OK_SCRAPE,
  },
  trend: { days: 30, points: [], pct_change: 3, is_all_time_low: null },
});

function page(items: WatchSummary[], total = items.length, offset = 0) {
  return { items, total, limit: 50, offset };
}

const openDialog = vi.fn();
function renderPage(route = "/") {
  return renderWithProviders(
    <AddProductDialogContext.Provider value={{ open: openDialog }}>
      <TooltipProvider>
        <WatchlistPage />
      </TooltipProvider>
    </AddProductDialogContext.Provider>,
    { route },
  );
}

function serve(items: WatchSummary[], total = items.length) {
  server.use(
    http.get("*/api/v1/watches/summary", ({ request }) => {
      const offset = Number(new URL(request.url).searchParams.get("offset") ?? 0);
      return HttpResponse.json(page(items, total, offset));
    }),
  );
}

const table = () => screen.getByRole("table");
const rowTitles = () =>
  within(table())
    .getAllByRole("row")
    .slice(1)
    .map((r) => within(r).getAllByRole("link")[0]!.textContent);

beforeEach(() => {
  vi.clearAllMocks();
  server.use(emptyNotificationsHandler());
});

describe("WatchlistPage scrape state", () => {
  it("shows Stock unknown and a scrape status badge in rows and cards", async () => {
    const flaky = watch(4, "Flaky Fan", {
      last_scraped_at: "2026-11-01T00:00:00Z",
      product: {
        id: 104,
        title: "Flaky Fan",
        url: "u",
        currency: "USD",
        current_price: "20.00",
        in_stock: null,
        image_url: null,
        scrape_status: "blocked",
        scrape_error_code: "blocked",
        scrape_error: "Store returned 403",
        next_scrape_at: null,
        supports_variants: false,
      },
    });
    serve([flaky]);
    renderPage();
    const t = within(await screen.findByRole("table"));
    expect(await t.findByText("Stock unknown")).toBeInTheDocument();
    expect(t.getByText("Blocked by site")).toBeInTheDocument();
    expect(t.queryByText("Unknown")).not.toBeInTheDocument();
  });
});

describe("WatchlistPage unpriced", () => {
  it("shows Checking price… for never-scraped unpriced watches (row and card)", async () => {
    const fresh = watch(5, "Fresh Item", {
      last_scraped_at: null,
      trend: { days: 30, points: [], pct_change: null, is_all_time_low: null },
      product: {
        id: 105,
        title: "Fresh Item",
        url: "u",
        currency: "USD",
        current_price: null,
        in_stock: null,
        image_url: null,
        ...OK_SCRAPE,
      },
    });
    serve([fresh]);
    renderPage();
    const t = within(await screen.findByRole("table"));
    expect(t.getByText("Checking price…")).toBeInTheDocument();
    expect(screen.getAllByText("Checking price…").length).toBeGreaterThan(1);
  });
});

describe("WatchlistPage", () => {
  it("renders rows, badges, sparkline label and mobile cards", async () => {
    serve([kettle, lamp, chair]);
    renderPage();
    await within(await screen.findByRole("table")).findByText("Acme Kettle");
    expect(screen.getByRole("heading", { name: "Watchlist" })).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
    const t = within(table());
    expect(t.queryByRole("columnheader", { name: /status/i })).not.toBeInTheDocument();
    expect(t.queryByText("At target")).not.toBeInTheDocument();
    expect(t.getByText("In stock")).toBeInTheDocument();
    expect(t.getByText("Out of stock")).toBeInTheDocument();
    expect(t.getByText("Unknown")).toBeInTheDocument();
    // Cozy Chair: $100.00 against a $35.00 target → red; Acme Kettle $39.99 → red too.
    expect(t.getByText("$100.00 USD")).toHaveAttribute("data-tone", "above");
    expect(t.getByText("$39.99 USD")).toHaveAttribute("data-tone", "above");
    expect(t.getAllByText("$35.00").length).toBeGreaterThan(0);
    expect(t.getByText(/−11\.1%/)).toBeInTheDocument();
    expect(t.getByText(/\+3\.0%/)).toBeInTheDocument();
    expect(t.getAllByRole("img", { name: "30-day trend: down 11.1%" }).length).toBe(1);
    expect(t.getAllByRole("img", { name: "30-day trend: no data yet" }).length).toBe(2);
    expect(t.getByRole("link", { name: "Acme Kettle" })).toHaveAttribute(
      "href",
      "/products/101",
    );
    // mobile cards rendered too
    const cards = within(screen.getByRole("list", { name: "Watchlist" }));
    expect(cards.getAllByRole("listitem")).toHaveLength(3);
  });

  it("renders thumbnails or placeholders in rows and cards", async () => {
    serve([kettle, lamp]);
    renderPage();
    await within(await screen.findByRole("table")).findByText("Acme Kettle");
    for (const root of [table(), screen.getByRole("list", { name: "Watchlist" })]) {
      const imgs = root.querySelectorAll("img");
      expect(imgs).toHaveLength(1);
      expect(imgs[0]).toHaveAttribute("src", "/api/v1/images/tok.en");
      expect(
        root.querySelectorAll('[data-testid="product-image-placeholder"]'),
      ).toHaveLength(1);
    }
  });

  it("orders by default and toggles sorting with aria-sort", async () => {
    serve([chair, lamp, kettle]);
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole("table");
    await waitFor(() =>
      expect(rowTitles()).toEqual(["Acme Kettle", "Cozy Chair", "Bright Lamp"]),
    );

    const productHead = within(table()).getByRole("columnheader", { name: "Product" });
    expect(productHead).toHaveAttribute("aria-sort", "none");
    await user.click(within(productHead).getByRole("button"));
    expect(productHead).toHaveAttribute("aria-sort", "ascending");
    expect(rowTitles()).toEqual(["Acme Kettle", "Bright Lamp", "Cozy Chair"]);
    await user.click(within(productHead).getByRole("button"));
    expect(productHead).toHaveAttribute("aria-sort", "descending");
    expect(rowTitles()).toEqual(["Cozy Chair", "Bright Lamp", "Acme Kettle"]);
  });

  it("pauses optimistically", async () => {
    serve([kettle]);
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.patch("*/api/v1/watches/1", async () => {
        await gate;
        return HttpResponse.json({ ...kettle, active: false });
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole("table");
    await user.click(
      within(table()).getByRole("button", { name: "Actions for Acme Kettle" }),
    );
    await user.click(await screen.findByRole("menuitem", { name: "Pause" }));
    await waitFor(() =>
      expect(
        within(table()).getByRole("link", { name: "Acme Kettle" }).closest("tr"),
      ).toHaveAttribute("data-paused", "true"),
    );
    release();
  });

  it("rolls back and toasts when pause fails", async () => {
    serve([kettle]);
    server.use(
      http.patch("*/api/v1/watches/1", () =>
        HttpResponse.json({ detail: "Boom" }, { status: 500 }),
      ),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole("table");
    await user.click(
      within(table()).getByRole("button", { name: "Actions for Acme Kettle" }),
    );
    await user.click(await screen.findByRole("menuitem", { name: "Pause" }));
    await waitFor(() => expect(toastMock.error).toHaveBeenCalled());
    await waitFor(() =>
      expect(within(table()).queryByText("Paused")).not.toBeInTheDocument(),
    );
  });

  it("offers Resume for paused watches and View details link", async () => {
    serve([lamp]);
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole("table");
    await user.click(
      within(table()).getByRole("button", { name: "Actions for Bright Lamp" }),
    );
    expect(await screen.findByRole("menuitem", { name: "Resume" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "View details" })).toHaveAttribute(
      "href",
      "/products/102",
    );
  });

  it("confirms and deletes", async () => {
    serve([kettle]);
    const del = vi.fn();
    server.use(
      http.delete("*/api/v1/watches/1", () => {
        del();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole("table");
    await user.click(
      within(table()).getByRole("button", { name: "Actions for Acme Kettle" }),
    );
    await user.click(await screen.findByRole("menuitem", { name: "Delete" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getByText("Stop watching Acme Kettle?")).toBeInTheDocument();
    expect(
      within(dialog).getByText("Your alert history for this product will be removed."),
    ).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(del).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(toastMock.success).toHaveBeenCalledWith("Stopped watching Acme Kettle"),
    );
  });

  it("shows the empty state and opens the add dialog", async () => {
    serve([]);
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText(/not watching anything yet/)).toBeInTheDocument();
    const buttons = screen.getAllByRole("button", { name: "Add product" });
    await user.click(buttons[buttons.length - 1]!);
    expect(openDialog).toHaveBeenCalledTimes(1);
  });

  it("header Add product button opens the dialog", async () => {
    serve([kettle]);
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole("table");
    await user.click(screen.getByRole("button", { name: "Add product" }));
    expect(openDialog).toHaveBeenCalledTimes(1);
  });

  it("shows an error card and retries", async () => {
    let fail = true;
    server.use(
      http.get("*/api/v1/watches/summary", () =>
        fail
          ? HttpResponse.json({ detail: "Server exploded" }, { status: 500 })
          : HttpResponse.json(page([kettle])),
      ),
    );
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Server exploded|went wrong|error/i,
    );
    fail = false;
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(
      await within(await screen.findByRole("table")).findByText("Acme Kettle"),
    ).toBeInTheDocument();
  });

  it("paginates via the page search param", async () => {
    const offsets: number[] = [];
    server.use(
      http.get("*/api/v1/watches/summary", ({ request }) => {
        const offset = Number(new URL(request.url).searchParams.get("offset") ?? 0);
        offsets.push(offset);
        return HttpResponse.json(page([offset === 0 ? kettle : chair], 137, offset));
      }),
    );
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText("Showing 1–50 of 137")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Showing 51–100 of 137")).toBeInTheDocument();
    expect(offsets).toContain(50);
    await user.click(screen.getByRole("button", { name: "Previous" }));
    expect(await screen.findByText("Showing 1–50 of 137")).toBeInTheDocument();
  });

  it("starts on the page given in the URL", async () => {
    const offsets: number[] = [];
    server.use(
      http.get("*/api/v1/watches/summary", ({ request }) => {
        offsets.push(Number(new URL(request.url).searchParams.get("offset")));
        return HttpResponse.json(page([chair], 137, 100));
      }),
    );
    renderPage("/?page=3");
    expect(await screen.findByText("Showing 101–137 of 137")).toBeInTheDocument();
    expect(offsets[0]).toBe(100);
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  });

  it("shows the alert strip above the watchlist", async () => {
    serve([kettle]);
    server.use(
      http.get("*/api/v1/notifications", () =>
        HttpResponse.json(pageOf([note(1)], 1, 0, 3)),
      ),
    );
    renderPage();
    expect(await screen.findByRole("region", { name: "Unread alerts" })).toBeVisible();
    await screen.findByRole("table");
  });
});
