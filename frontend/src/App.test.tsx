import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { api } from "@/api/client";
import { routes } from "@/router";
import { server } from "@/test/server";
import { createTestQueryClient } from "@/test/utils";

const USER = {
  id: 1,
  email: "ada@example.com",
  role: "user",
  created_at: "2026-11-01T00:00:00Z",
};

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const queryClient = createTestQueryClient();
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { router, queryClient };
}

function signedIn() {
  server.use(http.get("*/api/v1/auth/me", () => HttpResponse.json(USER)));
}

function signedOut() {
  server.use(
    http.get("*/api/v1/auth/me", () =>
      HttpResponse.json({ detail: "Could not validate credentials" }, { status: 401 }),
    ),
  );
}

afterEach(() => {
  document.cookie = "pw_csrf=; max-age=0; path=/";
});

describe("routing", () => {
  it("redirects a signed-out visitor from a protected page to login with next", async () => {
    signedOut();
    const { router } = renderAt("/products/7?range=30d");
    expect(
      await screen.findByRole("heading", { name: /log in|sign in/i }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
    expect(new URLSearchParams(router.state.location.search).get("next")).toBe(
      "/products/7?range=30d",
    );
  });

  it("shows the app shell for a signed-in user", async () => {
    signedIn();
    renderAt("/");
    expect(await screen.findByRole("navigation", { name: "Main" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Watchlist" })).toBeInTheDocument();
  });

  it("sends a signed-in user away from /login to the safe next path", async () => {
    signedIn();
    const { router } = renderAt("/login?next=%2Fnotifications");
    await waitFor(() => expect(router.state.location.pathname).toBe("/notifications"));
    expect(await screen.findByRole("heading", { name: "Alerts" })).toBeInTheDocument();
  });

  it("renders the 404 page for unknown paths", async () => {
    signedOut();
    renderAt("/no/such/page");
    expect(await screen.findByText(/page not found/i)).toBeInTheDocument();
  });

  it("logs in and lands on the requested page", async () => {
    let loggedIn = false;
    server.use(
      http.get("*/api/v1/auth/me", () =>
        loggedIn
          ? HttpResponse.json(USER)
          : HttpResponse.json({ detail: "nope" }, { status: 401 }),
      ),
      http.post("*/api/v1/auth/login", () => {
        loggedIn = true;
        return HttpResponse.json({ access_token: "t", token_type: "bearer" });
      }),
    );
    const user = userEvent.setup();
    const { router } = renderAt("/notifications");
    await user.type(await screen.findByLabelText(/email/i), USER.email);
    await user.type(screen.getByLabelText(/^password/i), "correct-horse");
    await user.click(screen.getByRole("button", { name: /log in|sign in/i }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/notifications"));
    expect(await screen.findByRole("heading", { name: "Alerts" })).toBeInTheDocument();
  });

  it("logs out with the CSRF header and returns to /login", async () => {
    signedIn();
    document.cookie = "pw_csrf=csrf-123; path=/";
    let csrfHeader: string | null = null;
    server.use(
      http.post("*/api/v1/auth/logout", ({ request }) => {
        csrfHeader = request.headers.get("X-CSRF-Token");
        signedOut();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    const { router } = renderAt("/");
    await screen.findByRole("navigation", { name: "Main" });
    await user.click(screen.getByRole("button", { name: "Log out" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
    expect(csrfHeader).toBe("csrf-123");
  });

  it("redirects to login when an API call returns 401 mid-session", async () => {
    signedIn();
    server.use(
      http.get("*/api/v1/watches", () =>
        HttpResponse.json({ detail: "expired" }, { status: 401 }),
      ),
    );
    const { router } = renderAt("/notifications");
    await screen.findByRole("navigation", { name: "Main" });
    signedOut();
    await api.GET("/api/v1/watches");
    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
    expect(new URLSearchParams(router.state.location.search).get("next")).toBe(
      "/notifications",
    );
  });
});

describe("App", () => {
  it("mounts the real router and providers", async () => {
    signedOut();
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    window.history.pushState({}, "", "/login");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: /log in|sign in/i }),
    ).toBeInTheDocument();
  });
});
