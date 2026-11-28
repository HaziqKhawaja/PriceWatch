import { StrictMode } from "react";
import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { meQueryKey } from "@/api/queries/auth";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { VerifyEmailPage } from "./VerifyEmailPage";

function serveVerify(status: number, body?: unknown) {
  const tokens: unknown[] = [];
  server.use(
    http.post("*/api/v1/auth/verify-email", async ({ request }) => {
      tokens.push(await request.json());
      return status === 204
        ? new HttpResponse(null, { status })
        : HttpResponse.json(body as never, { status });
    }),
  );
  return tokens;
}

describe("VerifyEmailPage", () => {
  it("shows Verifying, then success, and invalidates me", async () => {
    const tokens = serveVerify(204);
    const { queryClient } = renderWithProviders(<VerifyEmailPage />, {
      route: "/verify-email?token=abc",
    });
    queryClient.setQueryData(meQueryKey, { id: 1 });
    expect(screen.getByRole("heading", { name: "Verifying…" })).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Email verified" }),
    ).toBeInTheDocument();
    expect(tokens).toEqual([{ token: "abc" }]);
    expect(queryClient.getQueryState(meQueryKey)?.isInvalidated).toBe(true);
    expect(screen.getByRole("link", { name: "Go to watchlist" })).toHaveAttribute(
      "href",
      "/",
    );
    expect(document.title).toBe("Verify email · PriceWatch");
  });

  it("shows the server error with a hint to resend", async () => {
    serveVerify(400, { detail: "This verification link is invalid or has expired." });
    renderWithProviders(<VerifyEmailPage />, { route: "/verify-email?token=bad" });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This verification link is invalid or has expired.");
    expect(alert).toHaveTextContent("Send verification email");
    expect(screen.getByRole("heading", { name: "Could not verify" })).toBeInTheDocument();
  });

  it("shows the invalid-link error without calling the API when the token is missing", async () => {
    const tokens = serveVerify(204);
    renderWithProviders(<VerifyEmailPage />, { route: "/verify-email" });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This verification link is invalid or has expired.",
    );
    await new Promise((r) => setTimeout(r, 30));
    expect(tokens).toHaveLength(0);
  });

  it("posts only once under StrictMode", async () => {
    const tokens = serveVerify(204);
    renderWithProviders(
      <StrictMode>
        <VerifyEmailPage />
      </StrictMode>,
      { route: "/verify-email?token=abc" },
    );
    await screen.findByRole("heading", { name: "Email verified" });
    await waitFor(() => expect(tokens).toHaveLength(1));
  });
});
