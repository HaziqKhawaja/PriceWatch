import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { renderWithProviders } from "@/test/utils";
import { StockBadge } from "./StockBadge";

const renderBadge = (ui: React.ReactElement) =>
  renderWithProviders(<TooltipProvider>{ui}</TooltipProvider>);

describe("StockBadge", () => {
  it("renders in stock and out of stock", () => {
    const { rerender } = renderBadge(<StockBadge inStock />);
    expect(screen.getByText("In stock")).toBeInTheDocument();
    rerender(
      <TooltipProvider>
        <StockBadge inStock={false} />
      </TooltipProvider>,
    );
    expect(screen.getByText("Out of stock")).toBeInTheDocument();
  });

  it("shows plain Unknown for never-scraped products", () => {
    renderBadge(<StockBadge inStock={null} lastScrapedAt={null} />);
    expect(screen.getByText("Unknown")).toBeInTheDocument();
    expect(screen.queryByText("Stock unknown")).not.toBeInTheDocument();
  });

  it("shows Stock unknown with a tooltip after the first scrape", async () => {
    renderBadge(<StockBadge inStock={null} lastScrapedAt="2026-11-01T00:00:00Z" />);
    expect(screen.getByText("Stock unknown")).toBeInTheDocument();
    await userEvent.tab();
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "This store doesn't publish stock data",
    );
  });
});
