import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { RecentScrapes } from "./RecentScrapes";

function snaps(n: number, start: number) {
  return Array.from({ length: n }, (_, i) => ({
    scraped_at: new Date(Date.UTC(2026, 10, 1) - (start + i) * 3600_000).toISOString(),
    price: (40 + i).toFixed(2),
    in_stock: i % 2 === 0,
  }));
}

function page(url: string, total: number) {
  const u = new URL(url);
  const offset = Number(u.searchParams.get("offset") ?? 0);
  const limit = Number(u.searchParams.get("limit") ?? 20);
  const n = Math.min(limit, total - offset);
  return { items: snaps(n, offset), total, limit, offset };
}

const toggle = () => screen.getByRole("button", { name: "Recent scrapes" });

describe("RecentScrapes", () => {
  it("is collapsed by default and makes no request", async () => {
    // onUnhandledRequest: "error" would fail the test if a request fired.
    let calls = 0;
    server.use(
      http.get("*/api/v1/products/9/history", () => {
        calls++;
        return HttpResponse.json(page("http://x/?offset=0", 0));
      }),
    );
    renderWithProviders(<RecentScrapes productId={9} />);
    expect(toggle()).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 50));
    expect(calls).toBe(0);
  });

  it("expands, links aria-controls and loads page 1", async () => {
    const offsets: string[] = [];
    server.use(
      http.get("*/api/v1/products/9/history", ({ request }) => {
        offsets.push(new URL(request.url).searchParams.get("offset") ?? "");
        return HttpResponse.json(page(request.url, 5));
      }),
    );
    renderWithProviders(<RecentScrapes productId={9} />);
    await userEvent.click(toggle());
    expect(toggle()).toHaveAttribute("aria-expanded", "true");
    expect(
      document.getElementById(toggle().getAttribute("aria-controls")!),
    ).toBeVisible();
    expect(await screen.findByRole("table")).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(6);
    expect(screen.getByText("$40.00")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
    expect(offsets).toEqual(["0"]);
  });

  it("shows Unknown for snapshots without stock data", async () => {
    server.use(
      http.get("*/api/v1/products/9/history", () =>
        HttpResponse.json({
          items: [
            { scraped_at: "2026-11-01T00:00:00Z", price: "40.00", in_stock: null },
            { scraped_at: "2026-10-31T00:00:00Z", price: "41.00", in_stock: true },
          ],
          total: 2,
          limit: 20,
          offset: 0,
        }),
      ),
    );
    renderWithProviders(<RecentScrapes productId={9} />);
    await userEvent.click(toggle());
    expect(await screen.findByText("Unknown")).toBeInTheDocument();
    expect(screen.getByText("In stock")).toBeInTheDocument();
  });

  it("loads more at offset 20", async () => {
    const offsets: string[] = [];
    server.use(
      http.get("*/api/v1/products/9/history", ({ request }) => {
        offsets.push(new URL(request.url).searchParams.get("offset") ?? "");
        return HttpResponse.json(page(request.url, 25));
      }),
    );
    renderWithProviders(<RecentScrapes productId={9} />);
    await userEvent.click(toggle());
    await userEvent.click(await screen.findByRole("button", { name: "Load more" }));
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(26));
    expect(offsets).toEqual(["0", "20"]);
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("shows an error with retry", async () => {
    let fail = true;
    server.use(
      http.get("*/api/v1/products/9/history", ({ request }) =>
        fail
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json(page(request.url, 2)),
      ),
    );
    renderWithProviders(<RecentScrapes productId={9} />);
    await userEvent.click(toggle());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn't load recent scrapes",
    );
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("table")).toBeInTheDocument();
  });

  it("shows the empty state", async () => {
    server.use(
      http.get("*/api/v1/products/9/history", ({ request }) =>
        HttpResponse.json(page(request.url, 0)),
      ),
    );
    renderWithProviders(<RecentScrapes productId={9} />);
    await userEvent.click(toggle());
    expect(await screen.findByText("No scrapes recorded yet.")).toBeInTheDocument();
  });
});
