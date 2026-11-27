import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { RequireAuth } from "./RequireAuth";

function LoginProbe() {
  const location = useLocation();
  return <div>login page {location.search}</div>;
}

function renderGuard(route: string) {
  return renderWithProviders(
    <Routes>
      <Route path="/login" element={<LoginProbe />} />
      <Route element={<RequireAuth />}>
        <Route path="/secret" element={<div>secret content</div>} />
      </Route>
    </Routes>,
    { route },
  );
}

describe("RequireAuth", () => {
  it("shows a spinner while loading, then the outlet when signed in", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () => HttpResponse.json({ id: 1, email: "a@b.c" })),
    );
    renderGuard("/secret");
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(await screen.findByText("secret content")).toBeInTheDocument();
  });

  it("redirects to /login with the encoded current path when signed out", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    renderGuard("/secret?a=1&b=2");
    const probe = await screen.findByText(/login page/);
    expect(probe).toHaveTextContent(`?next=${encodeURIComponent("/secret?a=1&b=2")}`);
    expect(screen.queryByText("secret content")).not.toBeInTheDocument();
  });

  it("shows an error card with Retry on server errors, and recovers", async () => {
    let fail = true;
    server.use(
      http.get("*/api/v1/auth/me", () =>
        fail
          ? new HttpResponse(null, { status: 500 })
          : HttpResponse.json({ id: 1, email: "a@b.c" }),
      ),
    );
    renderGuard("/secret");
    expect(await screen.findByRole("alert")).toHaveTextContent(/something went wrong/i);
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("secret content")).toBeInTheDocument();
  });

  it("shows the network message when the server is unreachable", async () => {
    server.use(http.get("*/api/v1/auth/me", () => HttpResponse.error()));
    renderGuard("/secret");
    expect(await screen.findByRole("alert")).toHaveTextContent(/can't reach the server/i);
  });
});
