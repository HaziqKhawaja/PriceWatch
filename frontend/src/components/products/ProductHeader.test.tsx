import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Product } from "@/api/queries/products";
import { TooltipProvider } from "@/components/ui/tooltip";
import { renderWithProviders } from "@/test/utils";
import { ProductHeader } from "./ProductHeader";

const product: Product = {
  id: 3,
  retailer: { id: 1, name: "ShopAlpha", domain: "shopalpha.mock" },
  url: "https://shopalpha.mock/items/3",
  title: "Widget Pro",
  external_id: "3",
  currency: "USD",
  current_price: "39.99",
  in_stock: true,
  image_url: "/api/v1/images/tok.en",
  scrape_status: "ok",
  scrape_error_code: null,
  scrape_error: null,
  next_scrape_at: null,
  last_scraped_at: new Date(Date.now() - 2 * 3600_000).toISOString(),
  created_at: new Date().toISOString(),
} as Product;

function renderHeader(
  p: Product,
  rest: Partial<Parameters<typeof ProductHeader>[0]> = {},
) {
  return renderWithProviders(
    <TooltipProvider>
      <ProductHeader product={p} {...rest} />
    </TooltipProvider>,
  );
}

describe("ProductHeader", () => {
  it("renders the product image, or a placeholder when there is none", () => {
    const { container, unmount } = renderHeader(product);
    expect(container.querySelector("img")).toHaveAttribute(
      "src",
      "/api/v1/images/tok.en",
    );
    unmount();
    renderHeader({ ...product, image_url: null });
    expect(screen.getByTestId("product-image-placeholder")).toBeInTheDocument();
  });

  it("renders title, retailer, price, stock and last checked", () => {
    renderHeader(product);
    expect(
      screen.getByRole("heading", { level: 1, name: "Widget Pro" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "ShopAlpha" })).toBeInTheDocument();
    expect(screen.queryByText(/shopalpha\.mock/)).not.toBeInTheDocument();
    expect(screen.getByText("$39.99 USD")).toHaveAttribute("data-tone", "none");
    expect(screen.getByText("In stock")).toBeInTheDocument();
    expect(screen.getByText("Last checked 2h ago")).toBeInTheDocument();
    expect(screen.queryByText("All-time low")).not.toBeInTheDocument();
  });

  it("renders CAD prices with a CAD suffix", () => {
    renderHeader({ ...product, currency: "CAD" });
    expect(screen.getByText("$39.99 CAD")).toBeInTheDocument();
  });

  it("colors the price against the target", () => {
    const { unmount } = renderHeader(product, { targetPrice: "39.99" });
    expect(screen.getByTestId("current-price")).toHaveAttribute("data-tone", "below");
    expect(screen.getByTestId("current-price")).toHaveClass("text-price-down");
    unmount();
    renderHeader(product, { targetPrice: "30.00" });
    expect(screen.getByTestId("current-price")).toHaveAttribute("data-tone", "above");
    expect(screen.getByTestId("current-price")).toHaveClass("text-price-up");
  });

  it("opens the retailer link safely in a new tab", () => {
    renderHeader(product);
    const link = screen.getByRole("link", { name: "ShopAlpha" });
    expect(link).toHaveAttribute("href", product.url);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("handles null price and never-scraped products", () => {
    renderHeader({
      ...product,
      current_price: null,
      last_scraped_at: null,
      in_stock: null,
    });
    expect(screen.getByTestId("current-price")).toHaveTextContent("—");
    expect(screen.getByText("Not checked yet")).toBeInTheDocument();
    expect(screen.getByText("Unknown")).toBeInTheDocument();
  });

  it("shows Stock unknown once scraped with null stock", () => {
    renderHeader({ ...product, in_stock: null });
    expect(screen.getByText("Stock unknown")).toBeInTheDocument();
    expect(screen.queryByText("Unknown")).not.toBeInTheDocument();
  });

  it("shows a scrape status badge only when the status is not ok", () => {
    renderHeader({
      ...product,
      scrape_status: "disallowed",
      scrape_error_code: "disallowed_by_robots",
      scrape_error: "robots.txt disallows this URL",
    });
    expect(screen.getByText("Disallowed by robots.txt")).toBeInTheDocument();
  });

  it("hides the scrape status badge when ok", () => {
    renderHeader(product);
    expect(screen.queryByText("Fetch failing")).not.toBeInTheDocument();
    expect(screen.queryByText("Blocked by site")).not.toBeInTheDocument();
  });

  it("shows the absolute time in a tooltip on focus", async () => {
    renderHeader(product);
    await userEvent.tab();
    // first tabbable is the external link; tab again to the last-checked text
    await userEvent.tab();
    expect(await screen.findByRole("tooltip")).toHaveTextContent(/\d{4}/);
  });

  it("puts custom labels leftmost, before status and all-time low", () => {
    renderHeader(
      { ...product, scrape_status: "blocked" },
      { labels: <span>Paused</span>, isAllTimeLow: true, actions: <button>Act</button> },
    );
    const paused = screen.getByText("Paused");
    const row = paused.parentElement!;
    expect(row.firstElementChild).toBe(paused);
    expect(row).toHaveTextContent(/^Paused.*Blocked by site.*All-time low$/);
    expect(row).not.toContainElement(screen.getByRole("button", { name: "Act" }));
  });

  it("shows the all-time low badge and actions", () => {
    renderHeader(product, { isAllTimeLow: true, actions: <button>Act</button> });
    expect(screen.getByText("All-time low")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Act" })).toBeInTheDocument();
  });

  it("puts the next-update countdown last on the price row, pinned right", () => {
    const next = new Date(Date.now() + (3 * 3600 + 5 * 60 + 30) * 1000).toISOString();
    renderHeader({ ...product, next_scrape_at: next });
    const timer = screen.getByTestId("next-update");
    expect(timer).toHaveTextContent(/^Time until next update: 3h 0[45]m \d{2}s$/);
    expect(timer.parentElement?.lastElementChild).toBe(timer);
    expect(timer).toHaveClass("ml-auto");
    expect(timer.parentElement).toContainElement(screen.getByTestId("current-price"));
  });

  it("says any moment now when the product is due", () => {
    renderHeader({
      ...product,
      next_scrape_at: new Date(Date.now() - 60_000).toISOString(),
    });
    expect(screen.getByTestId("next-update")).toHaveTextContent(
      "Time until next update: any moment now",
    );
  });

  it("says not scheduled without a next scrape time", () => {
    renderHeader(product);
    expect(screen.getByTestId("next-update")).toHaveTextContent(
      "Time until next update: not scheduled",
    );
  });
});
