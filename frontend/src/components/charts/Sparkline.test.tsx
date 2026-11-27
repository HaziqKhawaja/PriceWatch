import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Sparkline } from "./Sparkline";

const pts = [
  { date: "2026-11-01", price: 10 },
  { date: "2026-11-02", price: 9 },
  { date: "2026-11-03", price: 8 },
];

describe("Sparkline", () => {
  it("labels a decrease", () => {
    const { container } = render(<Sparkline points={pts} pctChange={-11.1} />);
    expect(
      screen.getByRole("img", { name: "30-day trend: down 11.1%" }),
    ).toBeInTheDocument();
    expect(container.querySelector("path.recharts-line-curve")).toHaveAttribute(
      "stroke",
      "hsl(var(--price-down))",
    );
    expect(container.querySelectorAll("circle")).toHaveLength(1);
  });

  it("labels an increase", () => {
    const { container } = render(<Sparkline points={pts} pctChange={3} />);
    expect(
      screen.getByRole("img", { name: "30-day trend: up 3.0%" }),
    ).toBeInTheDocument();
    expect(container.querySelector("path.recharts-line-curve")).toHaveAttribute(
      "stroke",
      "hsl(var(--price-up))",
    );
  });

  it("labels flat", () => {
    render(<Sparkline points={pts} pctChange={0} />);
    expect(screen.getByRole("img", { name: "30-day trend: flat" })).toBeInTheDocument();
  });

  it("shows a placeholder with fewer than 2 points", () => {
    render(<Sparkline points={[pts[0]!]} pctChange={null} />);
    expect(
      screen.getByRole("img", { name: "30-day trend: no data yet" }),
    ).toHaveTextContent("—");
  });
});
