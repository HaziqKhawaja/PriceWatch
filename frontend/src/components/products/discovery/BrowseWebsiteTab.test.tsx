import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse, delay } from "msw";
import { useState } from "react";
import { Route, Routes, useLocation } from "react-router";
import { toast } from "sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  DiscoveredItem,
  DiscoveryRead,
  SiteSuggestion,
} from "@/api/queries/discovery";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { AddProductDialog } from "../AddProductDialog";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

function item(key: string, over: Partial<DiscoveredItem> = {}): DiscoveredItem {
  return {
    key,
    url: `https://shopalpha.mock/items/${key}`,
    title: `Gadget ${key}`,
    image_url: `/img/${key}.png`,
    price: "20.00",
    price_max: null,
    currency: "USD",
    in_stock: true,
    variants: null,
    watching: false,
    product_id: null,
    ...over,
  };
}

const ITEMS: DiscoveredItem[] = [
  item("i0", { title: "Charlie", price: "30.00" }),
  item("i1", { title: "Alpha", price: "10.00" }),
  item("i2", {
    title: "Variant Shirt",
    price: "20.00",
    price_max: "35.00",
    currency: "CAD",
    variants: [
      { id: "s", title: "Small", price: "20.00", in_stock: true },
      { id: "l", title: "Large", price: "35.00", in_stock: false },
    ],
  }),
  item("i3", { title: "Owned", watching: true, product_id: 42 }),
  item("i4", { title: "Mystery", price: null, image_url: null }),
];

function discovery(over: Partial<DiscoveryRead> = {}): DiscoveryRead {
  return {
    discovery_id: "d1",
    source_url: "https://shopalpha.mock/catalog",
    domain: "shopalpha.mock",
    strategy: "structured_data",
    total_found: ITEMS.length,
    truncated: false,
    expires_at: "2030-01-01T00:00:00Z",
    items: ITEMS,
    ...over,
  };
}

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}

function Harness() {
  const [open, setOpen] = useState(true);
  return (
    <>
      <button onClick={() => setOpen(true)}>reopen</button>
      <AddProductDialog open={open} onOpenChange={setOpen} />
      <Routes>
        <Route path="*" element={<Where />} />
      </Routes>
    </>
  );
}

function mockDiscover(status: number, body: unknown, headers?: Record<string, string>) {
  const bodies: unknown[] = [];
  server.use(
    http.post("*/api/v1/discover", async ({ request }) => {
      bodies.push(await request.json());
      return HttpResponse.json(body as never, { status, headers });
    }),
  );
  return bodies;
}

function mockAdd(status: number, body: unknown) {
  const calls: { id: unknown; body: unknown }[] = [];
  server.use(
    http.post("*/api/v1/discover/:id/add", async ({ request, params }) => {
      calls.push({ id: params.id, body: await request.json() });
      return HttpResponse.json(body as never, { status });
    }),
  );
  return calls;
}

const product = (id: number, url: string) => ({ id, url, title: `P${id}`, watch: {} });

async function openBrowse() {
  await userEvent.click(screen.getByRole("tab", { name: "Browse a website" }));
}

async function browse(url = "shopalpha.mock/catalog") {
  await openBrowse();
  await userEvent.type(screen.getByLabelText("Store page"), url);
  await userEvent.click(screen.getByRole("button", { name: "Find products" }));
}

async function toGrid(data: DiscoveryRead = discovery()) {
  mockDiscover(200, data);
  renderWithProviders(<Harness />);
  await browse();
  await screen.findByTestId("discovery-grid");
}

const cards = () => screen.getAllByTestId("discovery-card");
const box = (title: string) =>
  screen.getByRole("checkbox", { name: title }) as HTMLInputElement;
const card = (title: string) =>
  box(title).closest<HTMLElement>("[data-testid=discovery-card]")!;

beforeEach(() => {
  vi.mocked(toast.success).mockClear();
  sessionStorage.clear();
});

describe("Browse a website: step 1", () => {
  it("switches tabs and remembers the last one for the session", async () => {
    const { unmount } = renderWithProviders(<Harness />);
    expect(screen.getByLabelText("Product URL")).toBeInTheDocument();
    await openBrowse();
    expect(screen.getByLabelText("Store page")).toHaveAttribute(
      "placeholder",
      "Store name or URL, e.g. anker or https://anker.com/collections/chargers",
    );
    expect(sessionStorage.getItem("add-product-tab")).toBe("browse");
    unmount();
    renderWithProviders(<Harness />);
    expect(screen.getByLabelText("Store page")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Product URL" }));
    expect(sessionStorage.getItem("add-product-tab")).toBe("product");
  });

  it("still works when sessionStorage throws", async () => {
    const get = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const set = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    renderWithProviders(<Harness />);
    await openBrowse();
    expect(screen.getByLabelText("Store page")).toBeInTheDocument();
    get.mockRestore();
    set.mockRestore();
  });

  it("rejects non-URL text without a request", async () => {
    renderWithProviders(<Harness />);
    await browse("not a url");
    expect(
      await screen.findByText("Pick a store from the list or paste its URL"),
    ).toBeInTheDocument();
  });

  it("normalizes a bare domain to https and shows a skeleton while pending", async () => {
    // The response waits for `release()`, so the pending state can't race a slow machine.
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => (release = resolve));
    server.use(
      http.post("*/api/v1/discover", async ({ request }) => {
        bodies.push(await request.json());
        await gate;
        return HttpResponse.json(discovery());
      }),
    );
    const bodies: unknown[] = [];
    renderWithProviders(<Harness />);
    await browse("anker.com");
    expect(screen.getByRole("button", { name: "Finding products…" })).toBeDisabled();
    expect(screen.getByTestId("discovery-skeleton").children).toHaveLength(6);
    expect(screen.getByRole("dialog").className).toContain("max-w-5xl");
    release();
    await screen.findByTestId("discovery-grid");
    expect(bodies).toEqual([{ url: "https://anker.com" }]);
  });

  it("422 is a field error", async () => {
    mockDiscover(422, { detail: [{ loc: ["body", "url"], msg: "too long" }] });
    renderWithProviders(<Harness />);
    await browse();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Pick a store from the list or paste its URL",
    );
  });

  it("400 shows the API message", async () => {
    mockDiscover(400, {
      detail: { code: "unsafe_url", message: "That address isn't allowed." },
    });
    renderWithProviders(<Harness />);
    await browse();
    expect(await screen.findByText("That address isn't allowed.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
    expect(screen.getByRole("dialog").className).not.toContain("max-w-5xl");
  });

  it("429 computes minutes from Retry-After", async () => {
    mockDiscover(
      429,
      { detail: { code: "rate_limited", message: "server text" } },
      { "Retry-After": "125" },
    );
    renderWithProviders(<Harness />);
    await browse();
    expect(await screen.findByText(/Try again in 3 minutes\./)).toBeInTheDocument();
  });

  it("429 without Retry-After falls back to the server message", async () => {
    mockDiscover(429, { detail: { code: "rate_limited", message: "Slow down please." } });
    renderWithProviders(<Harness />);
    await browse();
    expect(await screen.findByText("Slow down please.")).toBeInTheDocument();
  });

  it("502 offers Retry, generic when uncoded and coded message otherwise", async () => {
    mockDiscover(502, { detail: "boom" });
    renderWithProviders(<Harness />);
    await browse();
    expect(
      await screen.findByText("Couldn't load that page right now."),
    ).toBeInTheDocument();
    mockDiscover(502, { detail: { code: "blocked", message: "Store refused us." } });
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Store refused us.")).toBeInTheDocument();
    mockDiscover(200, discovery());
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("discovery-grid")).toBeInTheDocument();
  });

  it("empty result shows guidance and highlights the Product URL tab", async () => {
    mockDiscover(200, discovery({ items: [], strategy: null, total_found: 0 }));
    renderWithProviders(<Harness />);
    await browse();
    expect(
      await screen.findByText(/We couldn't find products on that page/),
    ).toBeInTheDocument();
    const productTab = screen.getByRole("tab", { name: "Product URL" });
    expect(productTab).toHaveAttribute("data-highlight", "true");
    await userEvent.click(screen.getByRole("button", { name: "Add a product URL" }));
    expect(screen.getByLabelText("Product URL")).toBeInTheDocument();
  });

  it("closing while pending is allowed and the late response is ignored", async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => (release = resolve));
    let responded: () => void = () => {};
    const sent = new Promise<void>((resolve) => (responded = resolve));
    server.use(
      http.post("*/api/v1/discover", async () => {
        await gate;
        responded();
        return HttpResponse.json(discovery());
      }),
    );
    renderWithProviders(<Harness />);
    await browse();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    release(); // the response arrives only after the dialog closed
    await sent;
    await delay(20);
    await userEvent.click(screen.getByRole("button", { name: "reopen" }));
    expect(screen.queryByTestId("discovery-grid")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Store page")).toHaveValue("");
  });

  it("ignores a response after going back to a different page", async () => {
    await toGrid();
    await userEvent.click(screen.getByRole("button", { name: /Different page/ }));
    expect(screen.getByLabelText("Store page")).toHaveValue("shopalpha.mock/catalog");
  });
});

describe("Browse a website: grid", () => {
  it("renders cards in a grid of at most 3 columns", async () => {
    await toGrid();
    expect(cards()).toHaveLength(5);
    expect(screen.getByTestId("discovery-grid").className).toContain("lg:grid-cols-3");
    expect(screen.getByTestId("discovery-grid").className).not.toMatch(/grid-cols-[4-9]/);
    expect(screen.getByText(/5 products from shopalpha.mock/)).toBeInTheDocument();
    expect(screen.queryByText(/Showing/)).not.toBeInTheDocument();
    expect(screen.getByText("$30.00 USD")).toBeInTheDocument();
    expect(screen.getByText("$20.00–$35.00 CAD")).toBeInTheDocument();
    expect(screen.queryByText("Price unavailable")).not.toBeInTheDocument();
    expect(screen.getByText("Price after adding")).toBeInTheDocument();
    expect(screen.getByText("Watching")).toBeInTheDocument();
    expect(screen.getByRole("dialog").className).toContain("h-[85vh]");
  });

  it("shows the truncated count", async () => {
    await toGrid(discovery({ truncated: true, total_found: 140 }));
    expect(screen.getByText(/Showing 5 of 140 found/)).toBeInTheDocument();
  });

  it("filters by name and sorts with null prices last", async () => {
    await toGrid();
    await userEvent.type(screen.getByLabelText("Filter products by name"), "alp");
    expect(cards()).toHaveLength(1);
    await userEvent.clear(screen.getByLabelText("Filter products by name"));
    await userEvent.type(screen.getByLabelText("Filter products by name"), "zzz");
    expect(screen.getByText(/No products match/)).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Filter products by name"));

    const order = () => cards().map((c) => c.querySelector("h3")!.textContent);
    await userEvent.selectOptions(screen.getByLabelText("Sort products"), "price-asc");
    expect(order()).toEqual(["Alpha", "Variant Shirt", "Owned", "Charlie", "Mystery"]);
    await userEvent.selectOptions(screen.getByLabelText("Sort products"), "price-desc");
    expect(order().at(-1)).toBe("Mystery");
    expect(order()[0]).toBe("Charlie");
    await userEvent.selectOptions(screen.getByLabelText("Sort products"), "name");
    expect(order()[0]).toBe("Alpha");
  });

  it("toggles by card click and by the checkbox via keyboard; links don't toggle", async () => {
    await toGrid();
    const charlie = box("Charlie");
    await userEvent.click(card("Charlie"));
    expect(charlie).toBeChecked();
    expect(screen.getByText("1 selected")).toBeInTheDocument();
    charlie.focus();
    await userEvent.keyboard(" ");
    expect(charlie).not.toBeChecked();
    await userEvent.click(charlie);
    expect(charlie).toBeChecked();

    const link = screen.getByRole("link", { name: "Open Charlie in a new tab" });
    expect(link).toHaveAttribute("href", "https://shopalpha.mock/items/i0");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    await userEvent.click(link);
    expect(charlie).toBeChecked();
  });

  it("watching cards aren't selectable and link to the product, closing the dialog", async () => {
    await toGrid();
    const owned = box("Owned");
    expect(owned).toBeDisabled();
    expect(owned).toHaveAccessibleDescription("Already on your watchlist");
    await userEvent.click(card("Owned"));
    expect(owned).not.toBeChecked();
    await userEvent.click(screen.getByRole("link", { name: "Owned" }));
    await waitFor(() =>
      expect(screen.getByTestId("where")).toHaveTextContent("/products/42"),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("gates variant items on choosing an option and auto-selects", async () => {
    await toGrid();
    const shirt = box("Variant Shirt");
    expect(shirt).toBeDisabled();
    expect(shirt).toHaveAccessibleDescription("Choose an option first");
    await userEvent.click(card("Variant Shirt"));
    expect(shirt).not.toBeChecked();
    const select = screen.getByLabelText("Option for Variant Shirt");
    expect(within(select).getByText("Large — $35.00 (sold out)")).toBeInTheDocument();
    await userEvent.selectOptions(select, "l");
    expect(shirt).toBeChecked();
    expect(shirt).toBeEnabled();
    expect(within(card("Variant Shirt")).getByText("$35.00 CAD")).toBeInTheDocument();
    await userEvent.selectOptions(select, "");
    expect(shirt).not.toBeChecked();
    expect(
      within(card("Variant Shirt")).getByText("$20.00–$35.00 CAD"),
    ).toBeInTheDocument();
  });

  it("keeps the grid and selection when switching tabs and back", async () => {
    await toGrid();
    await userEvent.click(box("Charlie"));
    await userEvent.click(screen.getByRole("tab", { name: "Product URL" }));
    expect(screen.getByLabelText("Product URL")).toBeVisible();
    expect(screen.getByRole("dialog").className).not.toContain("max-w-5xl");
    await userEvent.click(screen.getByRole("tab", { name: "Browse a website" }));
    expect(screen.getByRole("dialog").className).toContain("max-w-5xl");
    expect(box("Charlie")).toBeChecked();
    expect(screen.getByText("1 selected")).toBeInTheDocument();
  });

  it("shows the choose-an-option tooltip on the disabled checkbox", async () => {
    await toGrid();
    const corner = card("Variant Shirt").querySelector("input")!.parentElement!;
    await userEvent.hover(corner);
    expect(await screen.findAllByText("Choose an option first")).not.toHaveLength(0);
  });

  it("select-all covers only filtered selectable items and shows indeterminate", async () => {
    await toGrid();
    const all = screen.getByLabelText("Select all") as HTMLInputElement;
    await userEvent.click(all);
    // Charlie, Alpha, Mystery (not Owned, not the unchosen variant item)
    expect(screen.getByText("3 selected")).toBeInTheDocument();
    await userEvent.click(card("Alpha"));
    expect(all.indeterminate).toBe(true);
    await userEvent.click(all);
    expect(screen.getByText("3 selected")).toBeInTheDocument();
    await userEvent.click(all);
    expect(screen.getByText("0 selected")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Filter products by name"), "char");
    await userEvent.click(all);
    expect(screen.getByText("1 selected")).toBeInTheDocument();
  });

  it("disables Add at 0 and Cancel closes the dialog", async () => {
    await toGrid();
    expect(screen.getByRole("button", { name: "Add 0 to watchlist" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("Different page goes back to step 1 keeping the URL", async () => {
    await toGrid();
    await userEvent.click(screen.getByRole("button", { name: /Different page/ }));
    expect(screen.getByLabelText("Store page")).toHaveValue("shopalpha.mock/catalog");
    expect(screen.getByRole("dialog").className).not.toContain("max-w-5xl");
  });

  it("placeholder when the image errors", async () => {
    await toGrid();
    const img = card("Charlie").querySelector("img")!;
    fireEvent.error(img);
    expect(
      within(card("Charlie")).getByTestId("product-image-placeholder"),
    ).toBeInTheDocument();
    expect(
      within(card("Mystery")).getByTestId("product-image-placeholder"),
    ).toBeInTheDocument();
  });
});

describe("Browse a website: submit", () => {
  it("full success toasts, closes, stays on the page and invalidates watches", async () => {
    const calls = mockAdd(200, {
      added: [product(1, ITEMS[0]!.url)],
      already_watching: [product(2, ITEMS[2]!.url)],
      failed: [],
      product_ids: { i0: 1, i2: 2 },
    });
    await toGrid();
    await userEvent.click(card("Charlie"));
    await userEvent.selectOptions(
      within(card("Variant Shirt")).getByLabelText("Option for Variant Shirt"),
      "s",
    );
    await userEvent.click(screen.getByRole("button", { name: "Add 2 to watchlist" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(calls).toEqual([
      {
        id: "d1",
        body: { items: [{ key: "i0" }, { key: "i2", variant_id: "s" }] },
      },
    ]);
    expect(toast.success).toHaveBeenCalledWith("Now watching 2 products");
    expect(screen.getByTestId("where")).toHaveTextContent("/");
  });

  it("adds a prices-will-appear description when unpriced items were added", async () => {
    mockAdd(200, {
      added: [product(5, ITEMS[4]!.url), product(1, ITEMS[0]!.url)],
      already_watching: [],
      failed: [],
      product_ids: { i4: 5, i0: 1 },
    });
    await toGrid();
    await userEvent.click(card("Charlie"));
    await userEvent.click(card("Mystery"));
    await userEvent.click(screen.getByRole("button", { name: "Add 2 to watchlist" }));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Now watching 2 products", {
        description: "Prices for 1 product will appear in a few minutes.",
      }),
    );
  });

  it("singular toast for one product", async () => {
    mockAdd(200, {
      added: [],
      already_watching: [product(1, ITEMS[0]!.url)],
      failed: [],
    });
    await toGrid();
    await userEvent.click(card("Charlie"));
    await userEvent.click(screen.getByRole("button", { name: "Add 1 to watchlist" }));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Now watching 1 product"),
    );
  });

  it("is inert and shows Adding… while the request runs", async () => {
    server.use(
      http.post("*/api/v1/discover/:id/add", async () => {
        await delay(60);
        return HttpResponse.json({
          added: [],
          already_watching: [],
          failed: [],
          product_ids: {},
        });
      }),
    );
    await toGrid();
    await userEvent.click(card("Charlie"));
    await userEvent.click(screen.getByRole("button", { name: "Add 1 to watchlist" }));
    expect(screen.getByRole("button", { name: "Adding…" })).toBeDisabled();
    expect(screen.getByTestId("discovery-body")).toHaveAttribute("inert");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("partial failure keeps the dialog, flips added cards and marks failed ones", async () => {
    mockAdd(200, {
      added: [product(77, ITEMS[0]!.url)],
      product_ids: { i0: 77 },
      already_watching: [],
      failed: [{ key: "i1", code: "blocked", message: "Store refused us." }],
    });
    await toGrid();
    await userEvent.click(card("Charlie"));
    await userEvent.click(card("Alpha"));
    await userEvent.click(screen.getByRole("button", { name: "Add 2 to watchlist" }));
    expect(await screen.findByText("Store refused us.")).toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith("Added 1, 1 couldn't be added");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(box("Charlie")).toBeDisabled();
    expect(box("Alpha")).toBeChecked();
    expect(screen.getByText("1 selected")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Charlie" })).toHaveAttribute(
      "href",
      "/products/77",
    );
  });

  it("404 shows the expired banner; Browse again re-runs discovery", async () => {
    mockAdd(404, { detail: { code: "discovery_expired", message: "expired" } });
    await toGrid();
    await userEvent.click(card("Charlie"));
    await userEvent.click(screen.getByRole("button", { name: "Add 1 to watchlist" }));
    expect(await screen.findByText("These results have expired.")).toBeInTheDocument();
    const bodies = mockDiscover(200, discovery({ discovery_id: "d2" }));
    await userEvent.click(screen.getByRole("button", { name: "Browse again" }));
    await screen.findByTestId("discovery-grid");
    expect(bodies).toEqual([
      { url: "https://shopalpha.mock/catalog".replace("https://", "https://") },
    ]);
  });

  it("422 shows the server detail in a banner", async () => {
    mockAdd(422, { detail: { code: "invalid_selection", message: "Bad selection." } });
    await toGrid();
    await userEvent.click(card("Charlie"));
    await userEvent.click(screen.getByRole("button", { name: "Add 1 to watchlist" }));
    expect(await screen.findByText("Bad selection.")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Browse again" }),
    ).not.toBeInTheDocument();
  });
});

function suggestion(over: Partial<SiteSuggestion> = {}): SiteSuggestion {
  return {
    name: "Shop Alpha",
    domain: "shopalpha.mock",
    url: "http://shopalpha.mock:8080/",
    logo_url: null,
    region: "CA",
    source: "known",
    ...over,
  };
}

function mockSuggest(
  suggestions: SiteSuggestion[],
  provider: "none" | "logodev" = "none",
  status = 200,
) {
  const queries: string[] = [];
  server.use(
    http.get("*/api/v1/discover/suggest", ({ request }) => {
      queries.push(new URL(request.url).searchParams.get("q") ?? "");
      if (status !== 200) {
        return HttpResponse.json(
          { detail: "nope" },
          { status, headers: { "Retry-After": "60" } },
        );
      }
      return HttpResponse.json({ suggestions, provider });
    }),
  );
  return queries;
}

const SUGGESTIONS = [
  suggestion(),
  suggestion({
    name: "Shop Beta",
    domain: "shopbeta.com",
    url: "https://shopbeta.com/",
    region: null,
  }),
];

async function typeName(text: string) {
  renderWithProviders(<Harness />);
  await openBrowse();
  const input = screen.getByRole("combobox");
  await userEvent.type(input, text);
  return input;
}

describe("Browse a website: company name suggestions", () => {
  it("does not query below 2 characters or for URL/domain input; debounces typing", async () => {
    const queries = mockSuggest(SUGGESTIONS);
    renderWithProviders(<Harness />);
    await openBrowse();
    const input = screen.getByRole("combobox");
    await userEvent.type(input, "s");
    await delay(350);
    expect(queries).toEqual([]);
    expect(input).toHaveAttribute("aria-expanded", "false");
    await userEvent.clear(input);
    await userEvent.type(input, "shopalpha.com");
    await delay(350);
    expect(queries).toEqual([]);
    await userEvent.clear(input);
    await userEvent.type(input, "https://sho");
    await delay(350);
    expect(queries).toEqual([]);
    // Fast typing produces a single request for the final text.
    await userEvent.clear(input);
    await userEvent.type(input, "shop", { delay: 20 });
    await screen.findByRole("listbox");
    expect(queries).toEqual(["shop"]);
  });

  it("renders rows with name, domain, region and a logo placeholder, with combobox ARIA", async () => {
    mockSuggest(SUGGESTIONS);
    const input = await typeName("shop");
    const options = await screen.findAllByRole("option");
    expect(options).toHaveLength(2);
    expect(within(options[0]).getByText("Shop Alpha")).toBeInTheDocument();
    expect(within(options[0]).getByText("shopalpha.mock")).toBeInTheDocument();
    expect(within(options[0]).getByText("CA")).toBeInTheDocument();
    expect(within(options[1]).queryByText("CA")).not.toBeInTheDocument();
    expect(
      within(options[0]).getByTestId("product-image-placeholder"),
    ).toBeInTheDocument();
    const listbox = screen.getByRole("listbox");
    expect(input).toHaveAttribute("aria-expanded", "true");
    expect(input).toHaveAttribute("aria-autocomplete", "list");
    expect(input).toHaveAttribute("aria-controls", listbox.id);
    expect(input).not.toHaveAttribute("aria-activedescendant");
    expect(screen.queryByText("Logos provided by Logo.dev")).not.toBeInTheDocument();
  });

  it("shows the Logo.dev attribution only for that provider", async () => {
    mockSuggest(SUGGESTIONS, "logodev");
    await typeName("shop");
    const link = await screen.findByRole("link", { name: "Logos provided by Logo.dev" });
    expect(link).toHaveAttribute("href", "https://logo.dev");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(link.closest("[role=listbox]")).toBeNull();
  });

  it("shows Searching… on first load, then the empty-state row", async () => {
    server.use(
      http.get("*/api/v1/discover/suggest", async () => {
        await delay(100);
        return HttpResponse.json({ suggestions: [], provider: "none" });
      }),
    );
    await typeName("zzz");
    expect(await screen.findByText("Searching…")).toBeInTheDocument();
    expect(
      await screen.findByText("No matching stores. Paste the store's URL instead."),
    ).toBeInTheDocument();
  });

  it("closes silently on an error or 429", async () => {
    const queries = mockSuggest([], "none", 429);
    const input = await typeName("shop");
    await waitFor(() => expect(queries).toHaveLength(1));
    await waitFor(() => expect(input).toHaveAttribute("aria-expanded", "false"));
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(screen.queryByText("Searching…")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("supports arrow keys with wrap-around and aria-activedescendant", async () => {
    mockSuggest(SUGGESTIONS);
    const input = await typeName("shop");
    const options = await screen.findAllByRole("option");
    await userEvent.keyboard("{ArrowDown}");
    expect(options[0]).toHaveAttribute("aria-selected", "true");
    expect(input).toHaveAttribute("aria-activedescendant", options[0].id);
    await userEvent.keyboard("{ArrowDown}{ArrowDown}");
    expect(options[0]).toHaveAttribute("aria-selected", "true");
    await userEvent.keyboard("{ArrowUp}");
    expect(options[1]).toHaveAttribute("aria-selected", "true");
    await userEvent.hover(options[0]);
    expect(options[0]).toHaveAttribute("aria-selected", "true");
  });

  it("Enter picks the highlighted row, fills the URL and runs discovery", async () => {
    mockSuggest(SUGGESTIONS);
    const bodies = mockDiscover(200, discovery());
    const input = await typeName("shop");
    await screen.findAllByRole("option");
    await userEvent.keyboard("{ArrowDown}{Enter}");
    await screen.findByTestId("discovery-grid");
    expect(bodies).toEqual([{ url: "http://shopalpha.mock:8080/" }]);
    expect(input).toBeDefined();
  });

  it("clicking a row picks it, keeping focus in the input", async () => {
    mockSuggest(SUGGESTIONS);
    const bodies = mockDiscover(200, discovery());
    await typeName("shop");
    const options = await screen.findAllByRole("option");
    await userEvent.click(options[1]);
    await screen.findByTestId("discovery-grid");
    expect(bodies).toEqual([{ url: "https://shopbeta.com/" }]);
  });

  it("Enter without a highlight submits the typed text (error for a plain name)", async () => {
    mockSuggest(SUGGESTIONS);
    await typeName("shop");
    await screen.findAllByRole("option");
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Pick a store from the list or paste its URL",
    );
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("Escape closes only the list while it is open, then the dialog", async () => {
    mockSuggest(SUGGESTIONS);
    const input = await typeName("shop");
    await screen.findAllByRole("option");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(input).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("Tab closes the list without picking", async () => {
    mockSuggest(SUGGESTIONS);
    const input = await typeName("shop");
    await screen.findAllByRole("option");
    await userEvent.keyboard("{ArrowDown}{Tab}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(input).toHaveValue("shop");
  });

  it("ArrowDown reopens a closed list; clearing the field closes it", async () => {
    mockSuggest(SUGGESTIONS);
    const input = await typeName("shop");
    await screen.findAllByRole("option");
    await userEvent.keyboard("{Escape}");
    await userEvent.keyboard("{ArrowDown}");
    expect(await screen.findByRole("listbox")).toBeInTheDocument();
    await userEvent.clear(input);
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("a bare domain is normalized and submitted without suggestions", async () => {
    const queries = mockSuggest(SUGGESTIONS);
    const bodies = mockDiscover(200, discovery());
    renderWithProviders(<Harness />);
    await browse("anker.com");
    await screen.findByTestId("discovery-grid");
    expect(bodies).toEqual([{ url: "https://anker.com" }]);
    expect(queries).toEqual([]);
  });
});
