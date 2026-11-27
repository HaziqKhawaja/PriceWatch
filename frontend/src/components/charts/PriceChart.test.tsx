import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { TrendPoint } from "@/api/queries/products";
import { ChartTooltipContent, PriceChart, PriceChartSkeleton } from "./PriceChart";

const series: TrendPoint[] = [
  { date: "2026-11-01", price: 44.99, ma_7: 44.99, ma_30: 44.99, in_stock: true },
  { date: "2026-11-02", price: 34.99, ma_7: 40, ma_30: 40, in_stock: false },
  { date: "2026-11-03", price: 39.99, ma_7: 40, ma_30: 40, in_stock: true },
];

describe("PriceChart", () => {
  it("renders a labelled figure with a summary and a line", () => {
    const { container } = render(
      <PriceChart series={series} targetPrice={null} rangeKey="90d" />,
    );
    expect(
      screen.getByRole("figure", { name: "Price history chart" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Price over the last 90 days: low $34.99, high $44.99, currently $39.99.",
      ),
    ).toHaveClass("sr-only");
    expect(container.querySelector("path.recharts-line-curve")).toBeInTheDocument();
  });

  it("shows the target label only when a target is set", () => {
    const { rerender } = render(
      <PriceChart series={series} targetPrice={35} rangeKey="all" />,
    );
    expect(screen.getByText("Target $35.00")).toBeInTheDocument();
    expect(screen.getByText(/over all recorded history/)).toBeInTheDocument();
    rerender(<PriceChart series={series} targetPrice={null} rangeKey="all" />);
    expect(screen.queryByText(/Target \$/)).not.toBeInTheDocument();
  });

  it("notes a far-off target in text instead of drawing it", () => {
    const { rerender } = render(
      <PriceChart series={series} targetPrice={999} rangeKey="90d" />,
    );
    expect(screen.getByText("Target $999.00 is above this range")).toBeInTheDocument();
    expect(screen.queryByText("Target $999.00")).not.toBeInTheDocument();
    rerender(<PriceChart series={series} targetPrice={1} rangeKey="90d" />);
    expect(screen.getByText("Target $1.00 is below this range")).toBeInTheDocument();
  });

  it("shows a message with fewer than 2 points", () => {
    render(<PriceChart series={[series[0]!]} targetPrice={null} rangeKey="30d" />);
    expect(screen.getByText(/Not enough history yet/)).toBeInTheDocument();
    expect(screen.queryByRole("figure")).not.toBeInTheDocument();
  });

  it("renders the skeleton", () => {
    render(<PriceChartSkeleton height={200} />);
    expect(screen.getByTestId("chart-skeleton")).toHaveStyle({ height: "200px" });
  });
});

describe("PriceChart with unknown stock", () => {
  it("renders a series containing null in_stock without crashing", () => {
    const unknown = series.map((p) => ({ ...p, in_stock: null }));
    render(<PriceChart series={unknown} targetPrice={null} rangeKey="30d" />);
    expect(screen.queryByTestId("chart-skeleton")).not.toBeInTheDocument();
  });
});

describe("ChartTooltipContent", () => {
  it("shows date, price and out-of-stock", () => {
    render(<ChartTooltipContent point={series[1]} />);
    expect(screen.getByText("Nov 2, 2026")).toBeInTheDocument();
    expect(screen.getByText("$34.99")).toBeInTheDocument();
    expect(screen.getByText("Out of stock")).toBeInTheDocument();
  });

  it("shows Stock unknown for null stock and nothing extra for in stock", () => {
    render(<ChartTooltipContent point={{ ...series[0]!, in_stock: null }} />);
    expect(screen.getByText("Stock unknown")).toBeInTheDocument();
    expect(screen.queryByText("Out of stock")).not.toBeInTheDocument();
  });

  it("omits out-of-stock when in stock and renders nothing without a point", () => {
    const { rerender, container } = render(<ChartTooltipContent point={series[0]} />);
    expect(screen.queryByText("Out of stock")).not.toBeInTheDocument();
    rerender(<ChartTooltipContent point={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
