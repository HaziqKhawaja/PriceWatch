import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { WatchSummary } from "@/api/queries/watches";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { PickVariantLink } from "./PickVariantLink";
import { WatchRowMenu } from "./WatchRowMenu";

const watch = (product: Record<string, unknown>) =>
  ({
    id: 1,
    product_id: 101,
    product: { id: 101, title: "Basecamp Tent", image_url: null, ...product },
    target_price: "35.00",
    notify_on_restock: false,
    active: true,
  }) as unknown as WatchSummary;

const variants = {
  product_id: 101,
  title: "Basecamp Tent",
  currency: "USD",
  current_variant_id: null,
  options: [{ name: "Size", values: ["S", "L"] }],
  variants: [
    { id: "1", title: "S", options: ["S"], price: "10.00", in_stock: true },
    { id: "2", title: "L", options: ["L"], price: "12.00", in_stock: true },
  ],
};

describe("PickVariantLink", () => {
  it("renders only for supported variant_required products", () => {
    const { container, rerender } = renderWithProviders(
      <PickVariantLink
        watch={watch({ supports_variants: true, scrape_error_code: "variant_required" })}
      />,
    );
    expect(screen.getByRole("button", { name: /Pick a variant/ })).toBeInTheDocument();
    rerender(
      <PickVariantLink
        watch={watch({ supports_variants: false, scrape_error_code: "variant_required" })}
      />,
    );
    expect(container).toBeEmptyDOMElement();
    rerender(
      <PickVariantLink
        watch={watch({ supports_variants: true, scrape_error_code: null })}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("opens the sheet", async () => {
    server.use(
      http.get("*/api/v1/products/101/variants", () => HttpResponse.json(variants)),
    );
    renderWithProviders(
      <PickVariantLink
        watch={watch({ supports_variants: true, scrape_error_code: "variant_required" })}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /Pick a variant/ }));
    expect(
      await screen.findByRole("dialog", { name: "Change variant" }),
    ).toBeInTheDocument();
    expect(await screen.findByRole("radio", { name: "S" })).toBeInTheDocument();
  });
});

describe("WatchRowMenu variant item", () => {
  it("shows Change variant and opens the sheet", async () => {
    server.use(
      http.get("*/api/v1/products/101/variants", () => HttpResponse.json(variants)),
    );
    const user = userEvent.setup();
    renderWithProviders(<WatchRowMenu watch={watch({ supports_variants: true })} />);
    await user.click(screen.getByRole("button", { name: "Actions for Basecamp Tent" }));
    await user.click(await screen.findByRole("menuitem", { name: "Change variant" }));
    expect(
      await screen.findByRole("dialog", { name: "Change variant" }),
    ).toBeInTheDocument();
  });

  it("labels the item Pick a variant for variant_required", async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <WatchRowMenu
        watch={watch({ supports_variants: true, scrape_error_code: "variant_required" })}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Actions for Basecamp Tent" }));
    expect(
      await screen.findByRole("menuitem", { name: "Pick a variant" }),
    ).toBeInTheDocument();
  });

  it("hides the item without supports_variants", async () => {
    const user = userEvent.setup();
    renderWithProviders(<WatchRowMenu watch={watch({ supports_variants: false })} />);
    await user.click(screen.getByRole("button", { name: "Actions for Basecamp Tent" }));
    await screen.findByRole("menuitem", { name: "Edit watch" });
    expect(screen.queryByRole("menuitem", { name: /variant/i })).not.toBeInTheDocument();
  });
});
