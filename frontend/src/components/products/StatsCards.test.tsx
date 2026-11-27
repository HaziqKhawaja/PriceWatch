import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { TrendStats } from "@/api/queries/products";
import { StatsCards } from "./StatsCards";

const stats: TrendStats = {
  current: 39.99,
  min: 34.99,
  max: 44.99,
  mean: 40,
  pct_change: -11.1,
  is_all_time_low: false,
  vs_30d_avg_pct: 3,
};

describe("StatsCards", () => {
  it("renders values", () => {
    render(<StatsCards stats={stats} />);
    expect(screen.getByText("Low / High").nextSibling).toHaveTextContent(
      "$34.99 / $44.99",
    );
    expect(screen.getByText("Average").nextSibling).toHaveTextContent("$40.00");
    expect(screen.getByText("Change").nextSibling).toHaveTextContent("−11.1%");
    expect(screen.getByText("vs 30-day avg").nextSibling).toHaveTextContent("+3.0%");
  });

  it("renders dashes for nulls", () => {
    render(
      <StatsCards
        stats={{
          ...stats,
          min: null,
          max: null,
          mean: null,
          pct_change: null,
          vs_30d_avg_pct: null,
        }}
      />,
    );
    expect(screen.getByText("Low / High").nextSibling).toHaveTextContent("— / —");
    expect(screen.getByText("Average").nextSibling).toHaveTextContent("—");
    expect(screen.getByText("Change").nextSibling).toHaveTextContent("—");
  });

  it("renders skeletons while loading", () => {
    render(<StatsCards stats={undefined} loading />);
    expect(screen.getAllByTestId("stat-skeleton")).toHaveLength(4);
  });
});
