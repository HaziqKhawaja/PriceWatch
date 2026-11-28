import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { RangeTabs } from "./RangeTabs";

describe("RangeTabs", () => {
  it("renders labelled tabs with the active one selected", () => {
    render(<RangeTabs value="90d" onChange={() => {}} />);
    expect(
      screen.getByRole("tablist", { name: "Price history range" }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual([
      "24H",
      "7D",
      "30D",
      "90D",
      "All",
    ]);
    expect(screen.getByRole("tab", { name: "90D" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("calls onChange on click", async () => {
    const onChange = vi.fn();
    render(<RangeTabs value="90d" onChange={onChange} />);
    await userEvent.click(screen.getByRole("tab", { name: "All" }));
    expect(onChange).toHaveBeenCalledWith("all");
  });

  it("supports arrow keys", async () => {
    const onChange = vi.fn();
    render(<RangeTabs value="90d" onChange={onChange} />);
    await userEvent.tab();
    await userEvent.keyboard("{ArrowLeft}");
    expect(onChange).toHaveBeenCalledWith("30d");
  });
});
