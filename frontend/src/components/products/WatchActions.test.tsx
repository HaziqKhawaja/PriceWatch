import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Watch } from "@/api/queries/watches";
import { renderWithProviders } from "@/test/utils";
import { WatchActions } from "./WatchActions";

const watch = {
  id: 1,
  product_id: 3,
  target_price: "35.00",
  notify_on_restock: true,
  active: true,
} as Watch;

describe("WatchActions", () => {
  it("shows a skeleton while loading", () => {
    renderWithProviders(
      <WatchActions watch={undefined} onEdit={vi.fn()} onCreate={vi.fn()} />,
    );
    expect(screen.getByTestId("watch-actions-loading")).toBeInTheDocument();
  });

  it("calls onCreate from the watch button when not watching", async () => {
    const onCreate = vi.fn();
    renderWithProviders(
      <WatchActions watch={null} onEdit={vi.fn()} onCreate={onCreate} />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Watch this product" }));
    expect(onCreate).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: "Edit watch" })).not.toBeInTheDocument();
  });

  it("shows watch badges and an always-present edit button", async () => {
    const onEdit = vi.fn();
    renderWithProviders(
      <WatchActions watch={watch} onEdit={onEdit} onCreate={vi.fn()} />,
    );
    expect(screen.getByText("Watching")).toBeInTheDocument();
    expect(screen.getByText("Target $35.00")).toBeInTheDocument();
    expect(screen.getByText("Restock alerts")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Edit watch" }));
    expect(onEdit).toHaveBeenCalledTimes(1);
  });

  it("shows Paused and hides empty badges", () => {
    renderWithProviders(
      <WatchActions
        watch={{ ...watch, active: false, target_price: null, notify_on_restock: false }}
        onEdit={vi.fn()}
        onCreate={vi.fn()}
      />,
    );
    expect(screen.getByText("Paused")).toBeInTheDocument();
    expect(screen.queryByText(/Target/)).not.toBeInTheDocument();
    expect(screen.queryByText("Restock alerts")).not.toBeInTheDocument();
  });
});
