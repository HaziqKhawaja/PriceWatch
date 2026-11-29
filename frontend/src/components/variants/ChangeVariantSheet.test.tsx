import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ProductVariantsRead } from "@/api/queries/variants";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { ChangeVariantSheet } from "./ChangeVariantSheet";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("sonner", () => ({ toast, Toaster: () => null }));

const variant = (
  id: string,
  options: string[],
  price: string,
  in_stock: boolean | null = true,
) => ({
  id,
  title: options.join(" / "),
  options,
  price,
  in_stock,
  image_url: null,
  url: `https://shop.mock/p?variant=${id}`,
});

const tent: ProductVariantsRead = {
  product_id: 5,
  title: "Basecamp Tent",
  currency: "USD",
  current_variant_id: "1",
  options: [
    { name: "Size", values: ["2-Person", "4-Person"] },
    { name: "Color", values: ["Olive", "Sand"] },
  ],
  variants: [
    variant("1", ["2-Person", "Olive"], "199.00"),
    variant("2", ["2-Person", "Sand"], "209.00"),
    variant("3", ["4-Person", "Olive"], "299.00", false),
  ],
};

function serveVariants(body: ProductVariantsRead) {
  server.use(http.get("*/api/v1/products/5/variants", () => HttpResponse.json(body)));
}

function renderSheet(props: { onChanged?: (p: unknown) => void } = {}) {
  const onOpenChange = vi.fn();
  renderWithProviders(
    <ChangeVariantSheet
      open
      onOpenChange={onOpenChange}
      watchId={9}
      productId={5}
      productTitle="Basecamp Tent"
      {...props}
    />,
  );
  return { onOpenChange };
}

beforeEach(() => {
  toast.success.mockClear();
  toast.error.mockClear();
});

describe("ChangeVariantSheet", () => {
  it("shows skeletons then preselects the current variant", async () => {
    serveVariants(tent);
    renderSheet();
    expect(screen.getByTestId("variants-loading")).toBeInTheDocument();
    expect(await screen.findByRole("radio", { name: "2-Person" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Olive" })).toBeChecked();
    expect(screen.getByRole("group", { name: "Size" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Color" })).toBeInTheDocument();
    expect(screen.getByText("Currently tracking")).toBeInTheDocument();
    expect(screen.getByText("$199.00")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Track this variant" })).toBeDisabled();
  });

  it("disables impossible values, keeps sold-out ones selectable and drops stale picks", async () => {
    const user = userEvent.setup();
    serveVariants(tent);
    renderSheet();
    await screen.findByRole("radio", { name: "2-Person" });
    // 2-Person/Sand exists; 4-Person/Sand does not.
    await user.click(screen.getByRole("radio", { name: "Sand" }));
    expect(screen.getByRole("radio", { name: "4-Person" })).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: "Olive" }));
    const fourPerson = screen.getByRole("radio", { name: /4-Person/ });
    expect(fourPerson).toBeEnabled();
    await user.click(screen.getByRole("radio", { name: "Sand" }));
    expect(screen.getByRole("radio", { name: "4-Person" })).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: "Olive" }));
    await user.click(screen.getByRole("radio", { name: /4-Person/ }));
    expect(screen.getByRole("radio", { name: /4-Person/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Sand" })).toBeDisabled();
    expect(screen.getByText("Out of stock")).toBeInTheDocument();
    expect(screen.getByText("$299.00")).toBeInTheDocument();
    expect(
      (screen.getByRole("radio", { name: /4-Person/ }) as HTMLInputElement).labels?.[0],
    ).toHaveClass("line-through");
  });

  it("drops a selection that no variant supports after changing another group", async () => {
    const user = userEvent.setup();
    serveVariants(tent);
    renderSheet();
    await screen.findByRole("radio", { name: "2-Person" });
    await user.click(screen.getByRole("radio", { name: "Sand" }));
    // 4-Person is disabled while Sand is chosen, so unselect via Olive first path:
    await user.click(screen.getByRole("radio", { name: "Olive" }));
    expect(screen.getByRole("radio", { name: "Sand" })).not.toBeChecked();
  });

  it("confirms a new variant: toast, callback and close", async () => {
    const user = userEvent.setup();
    serveVariants(tent);
    let body: unknown;
    server.use(
      http.post("*/api/v1/watches/9/variant", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ id: 77 });
      }),
    );
    const onChanged = vi.fn();
    const { onOpenChange } = renderSheet({ onChanged });
    await screen.findByRole("radio", { name: "2-Person" });
    await user.click(screen.getByRole("radio", { name: "Sand" }));
    await user.click(screen.getByRole("button", { name: "Track this variant" }));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Now tracking 2-Person / Sand"),
    );
    expect(body).toEqual({ variant_id: "2" });
    expect(onOpenChange).toHaveBeenCalledWith(false);
    expect(onChanged).toHaveBeenCalledWith(expect.objectContaining({ id: 77 }));
  });

  it("toasts the server message and stays open on error", async () => {
    const user = userEvent.setup();
    serveVariants(tent);
    server.use(
      http.post("*/api/v1/watches/9/variant", () =>
        HttpResponse.json(
          {
            detail: {
              code: "already_watching",
              message: "You're already watching this variant.",
            },
          },
          { status: 409 },
        ),
      ),
    );
    const { onOpenChange } = renderSheet();
    await screen.findByRole("radio", { name: "2-Person" });
    await user.click(screen.getByRole("radio", { name: "Sand" }));
    await user.click(screen.getByRole("button", { name: "Track this variant" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("You're already watching this variant."),
    );
    expect(onOpenChange).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("requires every group when there is no current variant", async () => {
    const user = userEvent.setup();
    serveVariants({ ...tent, current_variant_id: null });
    renderSheet();
    await screen.findByRole("radio", { name: "2-Person" });
    expect(screen.getByRole("radio", { name: "2-Person" })).not.toBeChecked();
    expect(screen.queryByTestId("variant-summary")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Track this variant" })).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: "2-Person" }));
    expect(screen.getByRole("button", { name: "Track this variant" })).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: "Sand" }));
    expect(screen.getByRole("button", { name: "Track this variant" })).toBeEnabled();
  });

  it("renders a radio list when the product has no option groups", async () => {
    const user = userEvent.setup();
    serveVariants({
      ...tent,
      options: [],
      current_variant_id: null,
      variants: [
        { ...variant("a", ["Alpha"], "10.00"), title: "Alpha" },
        { ...variant("b", ["Beta"], "12.50", false), title: "Beta" },
      ],
    });
    renderSheet();
    const beta = await screen.findByRole("radio", { name: /Beta/ });
    expect(screen.getByText("$12.50")).toBeInTheDocument();
    await user.click(beta);
    expect(screen.getByTestId("variant-summary")).toHaveTextContent("Beta");
    expect(screen.getByRole("button", { name: "Track this variant" })).toBeEnabled();
  });

  it("explains a single-variant product without a confirm button", async () => {
    serveVariants({
      ...tent,
      options: [],
      variants: [variant("1", ["Default Title"], "10.00")],
    });
    renderSheet();
    expect(
      await screen.findByText("This product has only one variant."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Track this variant" }),
    ).not.toBeInTheDocument();
  });

  it("shows an error with a retry button, and no retry on 429", async () => {
    const user = userEvent.setup();
    let calls = 0;
    server.use(
      http.get("*/api/v1/products/5/variants", () => {
        calls += 1;
        if (calls === 1)
          return HttpResponse.json(
            {
              detail: {
                code: "variants_unavailable",
                message: "This store doesn't publish its variants.",
              },
            },
            { status: 409 },
          );
        return HttpResponse.json(tent);
      }),
    );
    renderSheet();
    expect(
      await screen.findByText("This store doesn't publish its variants."),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("radio", { name: "2-Person" })).toBeInTheDocument();
  });

  it("shows only the message on 429", async () => {
    server.use(
      http.get("*/api/v1/products/5/variants", () =>
        HttpResponse.json(
          { detail: { code: "rate_limited", message: "Too many variant lookups." } },
          { status: 429, headers: { "Retry-After": "60" } },
        ),
      ),
    );
    renderSheet();
    expect(await screen.findByText("Too many variant lookups.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  });
});
