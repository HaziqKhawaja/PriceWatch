import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse, delay } from "msw";
import { useState } from "react";
import { Route, Routes, useLocation } from "react-router";
import { toast } from "sonner";
import { describe, expect, it, vi } from "vitest";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { AddProductDialog } from "./AddProductDialog";
import { AddProductDialogProvider } from "./AddProductDialogProvider";
import { useAddProductDialog } from "./add-product-context";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const URL_OK = "https://shopalpha.mock/items/1001";
const product = { id: 7, title: "Widget Pro", watch: {} };

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}

function Harness({ initialOpen = true }: { initialOpen?: boolean }) {
  const [open, setOpen] = useState(initialOpen);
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

function mockPost(status: number, body: unknown) {
  const bodies: unknown[] = [];
  server.use(
    http.post("*/api/v1/products", async ({ request }) => {
      bodies.push(await request.json());
      return HttpResponse.json(body as never, { status });
    }),
  );
  return bodies;
}

async function submit(url = URL_OK) {
  const input = screen.getByLabelText("Product URL");
  await userEvent.clear(input);
  await userEvent.type(input, url);
  await userEvent.click(screen.getByRole("button", { name: "Add product" }));
}

describe("AddProductDialog", () => {
  it("renders an accessible dialog with a focused field", () => {
    renderWithProviders(<Harness />);
    expect(screen.getByRole("dialog", { name: "Add a product" })).toBeInTheDocument();
    expect(screen.getByText(/Paste a product page URL/)).toBeInTheDocument();
    const input = screen.getByLabelText("Product URL");
    expect(input).toHaveAttribute("type", "url");
    expect(input).toHaveAttribute("placeholder", URL_OK);
    expect(input).toHaveFocus();
  });

  it.each([
    ["", "Enter a product URL"],
    ["not a url", "Enter a full product URL starting with http:// or https://"],
    ["ftp://shop.mock/x", "Enter a full product URL starting with http:// or https://"],
  ])("validates %j client-side without a request", async (value, message) => {
    renderWithProviders(<Harness />);
    if (value) await submit(value);
    else await userEvent.click(screen.getByRole("button", { name: "Add product" }));
    expect(await screen.findByText(message)).toBeInTheDocument();
    const input = screen.getByLabelText("Product URL");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription(message);
  });

  it("201: toasts, closes and navigates", async () => {
    const bodies = mockPost(201, product);
    renderWithProviders(<Harness />);
    await submit();
    await waitFor(() =>
      expect(screen.getByTestId("where")).toHaveTextContent("/products/7"),
    );
    expect(bodies).toEqual([{ url: URL_OK }]);
    expect(toast.success).toHaveBeenCalledWith("Now watching Widget Pro");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("200: toasts the already-tracked message and navigates", async () => {
    mockPost(200, product);
    renderWithProviders(<Harness />);
    await submit();
    await waitFor(() =>
      expect(screen.getByTestId("where")).toHaveTextContent("/products/7"),
    );
    expect(toast.success).toHaveBeenCalledWith("Added Widget Pro to your watchlist");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("201 with unknown stock adds the restock-alerts note to the toast", async () => {
    mockPost(201, { ...product, in_stock: null });
    renderWithProviders(<Harness />);
    await submit();
    await waitFor(() =>
      expect(screen.getByTestId("where")).toHaveTextContent("/products/7"),
    );
    expect(toast.success).toHaveBeenCalledWith("Now watching Widget Pro", {
      description:
        "Price tracked. This store doesn't publish stock data, so restock alerts aren't available.",
    });
  });

  it("400 with a coded detail shows the message and no retry", async () => {
    mockPost(400, {
      detail: {
        code: "variant_required",
        message: "This product has several variants. Paste a variant URL.",
      },
    });
    renderWithProviders(<Harness />);
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This product has several variants. Paste a variant URL.",
    );
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("502 with a coded detail shows its message (not the generic one) with retry", async () => {
    mockPost(502, {
      detail: { code: "blocked", message: "ShopAlpha is refusing PriceWatch right now." },
    });
    renderWithProviders(<Harness />);
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "ShopAlpha is refusing PriceWatch right now.",
    );
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("pending: shows fetching state and blocks every way of closing", async () => {
    server.use(
      http.post("*/api/v1/products", async () => {
        await delay(200);
        return HttpResponse.json(product, { status: 201 });
      }),
    );
    renderWithProviders(<Harness />);
    await submit();
    const button = await screen.findByRole("button", { name: "Fetching product…" });
    expect(button).toBeDisabled();
    expect(screen.getByLabelText("Product URL")).toBeDisabled();

    await userEvent.keyboard("{Escape}");
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.pointerDown(document.body);
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    await waitFor(() =>
      expect(screen.getByTestId("where")).toHaveTextContent("/products/7"),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("can be closed with Escape when idle", async () => {
    renderWithProviders(<Harness />);
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("400: shows the API detail inline and stays open", async () => {
    mockPost(400, { detail: "Unsupported retailer: example.com" });
    renderWithProviders(<Harness />);
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Unsupported retailer: example.com",
    );
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("422: shows the field error", async () => {
    mockPost(422, {
      detail: [{ loc: ["body", "url"], msg: "bad url", type: "url_parsing" }],
    });
    renderWithProviders(<Harness />);
    await submit();
    expect(
      await screen.findByText(
        "Enter a full product URL starting with http:// or https://",
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Product URL")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("502: shows the alert and Try again resubmits", async () => {
    let calls = 0;
    server.use(
      http.post("*/api/v1/products", () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 502 })
          : HttpResponse.json(product, { status: 201 });
      }),
    );
    renderWithProviders(<Harness />);
    await submit();
    expect(
      await screen.findByText("Couldn't fetch that product right now."),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() =>
      expect(screen.getByTestId("where")).toHaveTextContent("/products/7"),
    );
    expect(calls).toBe(2);
  });

  it("network failure: shows the network message", async () => {
    server.use(http.post("*/api/v1/products", () => HttpResponse.error()));
    renderWithProviders(<Harness />);
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(/Can't reach the server/);
  });

  it("other server errors show their message", async () => {
    mockPost(500, {});
    renderWithProviders(<Harness />);
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(/Something went wrong/);
  });

  it("reopening resets the field and errors", async () => {
    mockPost(400, { detail: "Unsupported retailer" });
    renderWithProviders(<Harness />);
    await submit();
    await screen.findByRole("alert");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await userEvent.click(screen.getByRole("button", { name: "reopen" }));
    expect(await screen.findByLabelText("Product URL")).toHaveValue("");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("AddProductDialogProvider", () => {
  function Opener() {
    const { open } = useAddProductDialog();
    return <button onClick={open}>go</button>;
  }

  it("renders the dialog closed and opens it via context", async () => {
    renderWithProviders(
      <AddProductDialogProvider>
        <Opener />
      </AddProductDialogProvider>,
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "go" }));
    expect(
      await screen.findByRole("dialog", { name: "Add a product" }),
    ).toBeInTheDocument();
  });

  describe("variant picker (SPEC 20.9)", () => {
    const TENT_URL = "https://deltashop.mock/products/tent";
    const v = (id: string, options: string[], price: string, in_stock = true) => ({
      id,
      title: options.join(" / "),
      options,
      price,
      in_stock,
      image_url: null,
      url: `${TENT_URL}?variant=${id}`,
    });
    const variantRequired = {
      detail: {
        code: "variant_required",
        message: "This product has several variants. Pick one to add it.",
        variants: {
          title: "Basecamp Tent",
          currency: "USD",
          options: [{ name: "Size", values: ["2-Person", "4-Person"] }],
          variants: [v("1", ["2-Person"], "199.00"), v("2", ["4-Person"], "299.00")],
        },
      },
    };

    function mockAdd(handler: (url: string) => Response | Promise<Response>) {
      const urls: string[] = [];
      server.use(
        http.post("*/api/v1/products", async ({ request }) => {
          const { url } = (await request.json()) as { url: string };
          urls.push(url);
          return handler(url);
        }),
      );
      return urls;
    }

    const respond = (url: string) =>
      url.includes("?variant=")
        ? HttpResponse.json(product, { status: 201 })
        : HttpResponse.json(variantRequired, { status: 400 });

    async function openPicker() {
      renderWithProviders(<Harness />);
      await submit(TENT_URL);
      await screen.findByText("Basecamp Tent has several variants. Pick one to track.");
    }

    it("shows the picker, then adds the chosen variant URL", async () => {
      const urls = mockAdd(respond);
      await openPicker();
      expect(screen.queryByLabelText("Product URL")).not.toBeInTheDocument();
      const confirm = screen.getByRole("button", { name: "Add this variant" });
      expect(confirm).toBeDisabled();
      await userEvent.click(screen.getByRole("radio", { name: "4-Person" }));
      expect(screen.getByText("$299.00")).toBeInTheDocument();
      await userEvent.click(confirm);
      await waitFor(() =>
        expect(screen.getByTestId("where")).toHaveTextContent("/products/7"),
      );
      expect(urls).toEqual([TENT_URL, `${TENT_URL}?variant=2`]);
      expect(toast.success).toHaveBeenCalledWith("Now watching Widget Pro");
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });

    it("Back returns to the form with the URL intact", async () => {
      mockAdd(respond);
      await openPicker();
      await userEvent.click(screen.getByRole("button", { name: "← Back" }));
      expect(screen.getByLabelText("Product URL")).toHaveValue(TENT_URL);
      expect(screen.queryByText(/has several variants/)).not.toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });

    it("shows errors inline and stays on the picker", async () => {
      mockAdd((url) =>
        url.includes("?variant=")
          ? HttpResponse.json(
              { detail: { code: "already_exists", message: "Nope, try later." } },
              { status: 502 },
            )
          : HttpResponse.json(variantRequired, { status: 400 }),
      );
      await openPicker();
      await userEvent.click(screen.getByRole("radio", { name: "2-Person" }));
      await userEvent.click(screen.getByRole("button", { name: "Add this variant" }));
      expect(await screen.findByText("Nope, try later.")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Add this variant" })).toBeEnabled();
    });

    it("locks the dialog while adding", async () => {
      mockAdd(async (url) => {
        if (!url.includes("?variant="))
          return HttpResponse.json(variantRequired, { status: 400 });
        await delay(200);
        return HttpResponse.json(product, { status: 201 });
      });
      await openPicker();
      await userEvent.click(screen.getByRole("radio", { name: "2-Person" }));
      await userEvent.click(screen.getByRole("button", { name: "Add this variant" }));
      expect(screen.getByRole("button", { name: "← Back" })).toBeDisabled();
      await userEvent.keyboard("{Escape}");
      expect(screen.getByRole("dialog")).toBeInTheDocument();
      await waitFor(() =>
        expect(screen.getByTestId("where")).toHaveTextContent("/products/7"),
      );
    });

    it("resets the picker when the tab changes or the dialog reopens", async () => {
      mockAdd(respond);
      await openPicker();
      await userEvent.click(screen.getByRole("tab", { name: "Browse a website" }));
      await userEvent.click(screen.getByRole("tab", { name: "Product URL" }));
      expect(screen.getByLabelText("Product URL")).toBeInTheDocument();
      expect(screen.queryByText(/has several variants/)).not.toBeInTheDocument();
    });

    it("without variants, variant_required shows the message", async () => {
      mockAdd(() =>
        HttpResponse.json(
          { detail: { code: "variant_required", message: "Use a variant link." } },
          { status: 400 },
        ),
      );
      renderWithProviders(<Harness />);
      await submit();
      expect(await screen.findByText("Use a variant link.")).toBeInTheDocument();
      expect(screen.getByLabelText("Product URL")).toBeInTheDocument();
    });
  });
});
