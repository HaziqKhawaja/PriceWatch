import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Watch } from "@/api/queries/watches";
import { renderWithProviders } from "@/test/utils";
import { WatchActions, WatchBadges } from "./WatchActions";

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

  it("shows only the edit button when watching", async () => {
    const onEdit = vi.fn();
    renderWithProviders(
      <WatchActions watch={watch} onEdit={onEdit} onCreate={vi.fn()} />,
    );
    expect(screen.queryByText("Watching")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Edit watch" }));
    expect(onEdit).toHaveBeenCalledTimes(1);
  });

  it("renders Watching first, then target and restock badges", () => {
    const { container } = renderWithProviders(<WatchBadges watch={watch} />);
    expect(container.textContent).toBe("WatchingTarget $35.00Restock alerts");
  });

  it("renders nothing when not watching", () => {
    const { container } = renderWithProviders(<WatchBadges watch={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows Paused and hides empty badges", () => {
    renderWithProviders(
      <WatchBadges
        watch={{ ...watch, active: false, target_price: null, notify_on_restock: false }}
      />,
    );
    expect(screen.getByText("Paused")).toBeInTheDocument();
    expect(screen.queryByText(/Target/)).not.toBeInTheDocument();
    expect(screen.queryByText("Restock alerts")).not.toBeInTheDocument();
  });
});

describe("WatchActions variant button", () => {
  it("shows Change variant (outline) only when a handler is given", async () => {
    const onChangeVariant = vi.fn();
    const { rerender } = renderWithProviders(
      <WatchActions
        watch={watch}
        onEdit={vi.fn()}
        onCreate={vi.fn()}
        onChangeVariant={onChangeVariant}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Change variant" }));
    expect(onChangeVariant).toHaveBeenCalledTimes(1);
    rerender(<WatchActions watch={watch} onEdit={vi.fn()} onCreate={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /variant/i })).not.toBeInTheDocument();
  });

  it("reads Pick a variant when a variant is required", () => {
    renderWithProviders(
      <WatchActions
        watch={watch}
        onEdit={vi.fn()}
        onCreate={vi.fn()}
        onChangeVariant={vi.fn()}
        variantRequired
      />,
    );
    expect(screen.getByRole("button", { name: "Pick a variant" })).toBeInTheDocument();
  });
});
