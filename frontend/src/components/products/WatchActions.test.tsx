import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { toast } from "sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Watch } from "@/api/queries/watches";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { WatchActions } from "./WatchActions";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const watch = {
  id: 1,
  product_id: 3,
  target_price: "35.00",
  notify_on_restock: true,
  active: true,
} as Watch;

beforeEach(() => vi.clearAllMocks());

describe("WatchActions", () => {
  it("shows a skeleton while loading", () => {
    renderWithProviders(<WatchActions productId={3} watch={undefined} />);
    expect(screen.getByTestId("watch-actions-loading")).toBeInTheDocument();
  });

  it("creates a watch and toasts on success", async () => {
    const bodies: unknown[] = [];
    server.use(
      http.post("*/api/v1/watches", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json(watch as never, { status: 201 });
      }),
    );
    renderWithProviders(<WatchActions productId={3} watch={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Watch this product" }));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Now watching this product"),
    );
    expect(bodies).toEqual([{ product_id: 3, notify_on_restock: false }]);
  });

  it("disables the button while pending", async () => {
    server.use(
      http.post("*/api/v1/watches", async () => {
        await new Promise((r) => setTimeout(r, 100));
        return HttpResponse.json(watch as never, { status: 201 });
      }),
    );
    renderWithProviders(<WatchActions productId={3} watch={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Watch this product" }));
    expect(screen.getByRole("button", { name: "Watch this product" })).toBeDisabled();
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
  });

  it("toasts on 409", async () => {
    server.use(
      http.post("*/api/v1/watches", () =>
        HttpResponse.json({ detail: "Already watching" }, { status: 409 }),
      ),
    );
    renderWithProviders(<WatchActions productId={3} watch={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Watch this product" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("You're already watching this product"),
    );
  });

  it("toasts the message on other errors", async () => {
    server.use(
      http.post("*/api/v1/watches", () =>
        HttpResponse.json({ detail: "Product not found" }, { status: 404 }),
      ),
    );
    renderWithProviders(<WatchActions productId={3} watch={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Watch this product" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(1));
    expect(toast.error).not.toHaveBeenCalledWith("You're already watching this product");
  });

  it("shows watch badges and an edit button only with onEdit", async () => {
    const onEdit = vi.fn();
    const { rerender } = renderWithProviders(
      <WatchActions productId={3} watch={watch} onEdit={onEdit} />,
    );
    expect(screen.getByText("Watching")).toBeInTheDocument();
    expect(screen.getByText("Target $35.00")).toBeInTheDocument();
    expect(screen.getByText("Restock alerts")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Edit watch" }));
    expect(onEdit).toHaveBeenCalledTimes(1);
    rerender(<WatchActions productId={3} watch={watch} />);
    expect(screen.queryByRole("button", { name: "Edit watch" })).not.toBeInTheDocument();
  });

  it("shows Paused and hides empty badges", () => {
    renderWithProviders(
      <WatchActions
        productId={3}
        watch={{ ...watch, active: false, target_price: null, notify_on_restock: false }}
      />,
    );
    expect(screen.getByText("Paused")).toBeInTheDocument();
    expect(screen.queryByText(/Target/)).not.toBeInTheDocument();
    expect(screen.queryByText("Restock alerts")).not.toBeInTheDocument();
  });
});
