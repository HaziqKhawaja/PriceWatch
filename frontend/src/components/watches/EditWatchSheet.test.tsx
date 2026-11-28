import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { toast } from "sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Watch } from "@/api/queries/watches";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { EditWatchSheet } from "./EditWatchSheet";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const watch = {
  id: 7,
  product_id: 3,
  target_price: "35.00",
  notify_on_restock: false,
  webhook_url: null,
  active: true,
} as Watch;

beforeEach(() => vi.clearAllMocks());

function setup(w: Watch | null = watch, extra: { onDeleted?: () => void } = {}) {
  const onOpenChange = vi.fn();
  const utils = renderWithProviders(
    <EditWatchSheet
      open
      onOpenChange={onOpenChange}
      productTitle="Acme Kettle"
      watch={w}
      productId={3}
      {...extra}
    />,
  );
  return { onOpenChange, user: userEvent.setup(), ...utils };
}

function capturePatch(status = 200, body: unknown = watch) {
  const bodies: unknown[] = [];
  server.use(
    http.patch("*/api/v1/watches/7", async ({ request }) => {
      bodies.push(await request.json());
      return HttpResponse.json(body as never, { status });
    }),
  );
  return bodies;
}

const price = () => screen.getByLabelText("Target price");
const webhook = () => screen.getByLabelText("Webhook URL");
const save = () => screen.getByRole("button", { name: "Save changes" });

describe("EditWatchSheet currency prefix", () => {
  it("shows $ by default and CA$ for CAD products", () => {
    const { unmount } = renderWithProviders(
      <EditWatchSheet
        open
        onOpenChange={vi.fn()}
        productTitle="Acme Kettle"
        watch={watch}
        productId={3}
      />,
    );
    expect(screen.getByText("$")).toBeInTheDocument();
    unmount();
    renderWithProviders(
      <EditWatchSheet
        open
        onOpenChange={vi.fn()}
        productTitle="Acme Kettle"
        watch={watch}
        productId={3}
        currency="CAD"
      />,
    );
    expect(screen.getByText("CA$")).toBeInTheDocument();
  });
});

describe("EditWatchSheet unknown stock", () => {
  function setupUnknown(stockUnknown: boolean, w: Watch = watch) {
    return renderWithProviders(
      <EditWatchSheet
        open
        onOpenChange={vi.fn()}
        productTitle="Acme Kettle"
        watch={w}
        productId={3}
        stockUnknown={stockUnknown}
      />,
    );
  }

  it("disables the restock toggle with an explanation", () => {
    setupUnknown(true);
    const toggle = screen.getByRole("switch", { name: "Restock alerts" });
    expect(toggle).toBeDisabled();
    expect(toggle).toHaveAccessibleDescription(
      "Unavailable: this store doesn't publish stock data.",
    );
  });

  it("keeps the saved value untouched and leaves Save disabled", () => {
    setupUnknown(true, { ...watch, notify_on_restock: true });
    expect(screen.getByRole("switch", { name: "Restock alerts" })).toBeChecked();
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  });

  it("leaves the toggle enabled when stock is known", () => {
    setupUnknown(false);
    expect(screen.getByRole("switch", { name: "Restock alerts" })).toBeEnabled();
    expect(screen.getByText("Alert me when it comes back in stock")).toBeInTheDocument();
  });
});

describe("EditWatchSheet edit mode", () => {
  it("fills initial values and disables Save when unchanged", () => {
    setup();
    expect(screen.getByText("Edit watch")).toBeInTheDocument();
    expect(screen.getByText("Acme Kettle")).toBeInTheDocument();
    expect(price()).toHaveValue("35.00");
    expect(webhook()).toHaveValue("");
    expect(screen.getByRole("switch", { name: "Active" })).toBeChecked();
    expect(screen.getByTestId("watch-active-state")).toHaveTextContent("Active");
    expect(save()).toBeDisabled();
  });

  it("validates price and webhook", async () => {
    const { user } = setup();
    await user.clear(price());
    await user.type(price(), "12.345");
    await user.type(webhook(), "ftp://x");
    await user.click(save());
    expect(await screen.findByText("Enter a price like 34.99")).toBeInTheDocument();
    expect(
      screen.getByText("Enter a full URL starting with http:// or https://"),
    ).toBeInTheDocument();
    expect(price()).toHaveAttribute("aria-invalid", "true");
    await user.clear(price());
    await user.type(price(), "0");
    await user.click(save());
    expect(await screen.findByText("Enter a price like 34.99")).toBeInTheDocument();
  });

  it("sends only changed fields", async () => {
    const bodies = capturePatch();
    const { user, onOpenChange } = setup();
    await user.clear(price());
    await user.type(price(), "30");
    await user.click(save());
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Watch updated"));
    expect(bodies).toEqual([{ target_price: "30.00" }]);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("sends explicit null when clearing target price, and toggles", async () => {
    const bodies = capturePatch();
    const { user } = setup();
    await user.clear(price());
    await user.click(screen.getByRole("switch", { name: "Active" }));
    expect(screen.getByTestId("watch-active-state")).toHaveTextContent("Paused");
    await user.click(screen.getByRole("switch", { name: "Restock alerts" }));
    await user.type(webhook(), "https://hook.example/x");
    await user.click(save());
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toEqual({
      target_price: null,
      active: false,
      notify_on_restock: true,
      webhook_url: "https://hook.example/x",
    });
  });

  it("shows webhook 422 message on the field", async () => {
    capturePatch(422, {
      detail: [
        {
          loc: ["body", "webhook_url"],
          msg: "Value error, Webhook host is not allowed",
          type: "value_error",
        },
      ],
    });
    const { user, onOpenChange } = setup();
    await user.type(webhook(), "http://127.0.0.1/x");
    await user.click(save());
    expect(await screen.findByText("Webhook host is not allowed")).toBeInTheDocument();
    expect(webhook()).toHaveAttribute("aria-invalid", "true");
    expect(onOpenChange).not.toHaveBeenCalled();
  });

  it("shows a form-level alert on other errors", async () => {
    capturePatch(500, { detail: "Boom" });
    const { user } = setup();
    await user.type(webhook(), "https://a.example");
    await user.click(save());
    expect(await screen.findByText("Boom")).toBeInTheDocument();
  });

  it("deletes after confirmation", async () => {
    const del = vi.fn();
    server.use(
      http.delete("*/api/v1/watches/7", () => {
        del();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const onDeleted = vi.fn();
    const { user, onOpenChange } = setup(watch, { onDeleted });
    await user.click(screen.getByRole("button", { name: "Stop watching" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getByText("Stop watching Acme Kettle?")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Stop watching" }));
    await waitFor(() => expect(onDeleted).toHaveBeenCalled());
    expect(del).toHaveBeenCalled();
    expect(toast.success).toHaveBeenCalledWith("Stopped watching Acme Kettle");
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("toasts when delete fails", async () => {
    server.use(
      http.delete("*/api/v1/watches/7", () =>
        HttpResponse.json({ detail: "Nope" }, { status: 500 }),
      ),
    );
    const { user } = setup();
    await user.click(screen.getByRole("button", { name: "Stop watching" }));
    const dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Stop watching" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Nope"));
  });

  it("closes immediately when clean", async () => {
    const { user, onOpenChange } = setup();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("asks before discarding when dirty", async () => {
    const { user, onOpenChange } = setup();
    await user.type(webhook(), "https://a.example");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getByText("Discard changes?")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Keep editing" }));
    expect(onOpenChange).not.toHaveBeenCalled();
    expect(webhook()).toHaveValue("https://a.example");
    await user.keyboard("{Escape}");
    const again = await screen.findByRole("alertdialog");
    await user.click(within(again).getByRole("button", { name: "Discard" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});

describe("EditWatchSheet create mode", () => {
  it("posts the new watch with only filled fields", async () => {
    const bodies: unknown[] = [];
    server.use(
      http.post("*/api/v1/watches", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json(watch as never, { status: 201 });
      }),
    );
    const { user, onOpenChange } = setup(null);
    expect(screen.getByText("Watch this product")).toBeInTheDocument();
    expect(screen.queryByRole("switch", { name: "Active" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Stop watching" }),
    ).not.toBeInTheDocument();
    await user.type(price(), "29.5");
    await user.click(screen.getByRole("button", { name: "Start watching" }));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Now watching this product"),
    );
    expect(bodies).toEqual([
      { product_id: 3, notify_on_restock: false, target_price: "29.50" },
    ]);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("handles 409 by toasting and closing", async () => {
    server.use(
      http.post("*/api/v1/watches", () =>
        HttpResponse.json({ detail: "Already watching" }, { status: 409 }),
      ),
    );
    const { user, onOpenChange } = setup(null);
    await user.click(screen.getByRole("button", { name: "Start watching" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("You're already watching this product"),
    );
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});
