import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { UnsubscribePage } from "./UnsubscribePage";

function serveUnsubscribe(
  status = 200,
  body: unknown = { product_title: "Acme Kettle" },
) {
  const calls: Array<string | null> = [];
  server.use(
    http.post("*/api/v1/email/unsubscribe", ({ request }) => {
      calls.push(new URL(request.url).searchParams.get("token"));
      return HttpResponse.json(body as never, { status });
    }),
  );
  return calls;
}

describe("UnsubscribePage", () => {
  it("asks first and does nothing on load", async () => {
    const calls = serveUnsubscribe();
    renderWithProviders(<UnsubscribePage />, { route: "/unsubscribe?token=tk" });
    expect(
      screen.getByRole("heading", { name: "Stop email alerts for this product?" }),
    ).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 30));
    expect(calls).toHaveLength(0);
    expect(document.title).toBe("Unsubscribe · PriceWatch");
  });

  it("confirms and shows the product title", async () => {
    const calls = serveUnsubscribe();
    renderWithProviders(<UnsubscribePage />, { route: "/unsubscribe?token=tk" });
    await userEvent.click(screen.getByRole("button", { name: "Stop email alerts" }));
    expect(
      await screen.findByRole("heading", {
        name: "Email alerts are off for Acme Kettle",
      }),
    ).toBeInTheDocument();
    expect(calls).toEqual(["tk"]);
    expect(screen.queryByRole("button", { name: "Stop email alerts" })).toBeNull();
  });

  it("handles a watch that no longer exists", async () => {
    serveUnsubscribe(200, { product_title: null });
    renderWithProviders(<UnsubscribePage />, { route: "/unsubscribe?token=tk" });
    await userEvent.click(screen.getByRole("button", { name: "Stop email alerts" }));
    expect(
      await screen.findByRole("heading", { name: "Email alerts are off" }),
    ).toBeInTheDocument();
  });

  it("shows the server error and allows a retry", async () => {
    serveUnsubscribe(400, { detail: "This unsubscribe link is invalid." });
    renderWithProviders(<UnsubscribePage />, { route: "/unsubscribe?token=bad" });
    await userEvent.click(screen.getByRole("button", { name: "Stop email alerts" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This unsubscribe link is invalid.",
    );
    expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
  });

  it("shows the invalid-link error with no button when the token is missing", async () => {
    const calls = serveUnsubscribe();
    renderWithProviders(<UnsubscribePage />, { route: "/unsubscribe" });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This unsubscribe link is invalid.",
    );
    expect(screen.queryByRole("button", { name: /Stop email alerts/ })).toBeNull();
    expect(calls).toHaveLength(0);
  });
});
