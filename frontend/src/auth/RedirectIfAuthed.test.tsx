import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { Route, Routes } from "react-router";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { RedirectIfAuthed } from "./RedirectIfAuthed";

function renderGuard(route: string) {
  return renderWithProviders(
    <Routes>
      <Route element={<RedirectIfAuthed />}>
        <Route path="/login" element={<div>login form</div>} />
      </Route>
      <Route path="/" element={<div>home</div>} />
      <Route path="/products/:id" element={<div>product page</div>} />
    </Routes>,
    { route },
  );
}

const signedIn = () =>
  server.use(
    http.get("*/api/v1/auth/me", () => HttpResponse.json({ id: 1, email: "a@b.c" })),
  );
const signedOut = () =>
  server.use(
    http.get("*/api/v1/auth/me", () =>
      HttpResponse.json({ detail: "x" }, { status: 401 }),
    ),
  );

describe("RedirectIfAuthed", () => {
  it("renders the outlet when signed out (after a spinner)", async () => {
    signedOut();
    renderGuard("/login");
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(await screen.findByText("login form")).toBeInTheDocument();
  });

  it("redirects signed-in users to a safe next target", async () => {
    signedIn();
    renderGuard("/login?next=%2Fproducts%2F3");
    expect(await screen.findByText("product page")).toBeInTheDocument();
  });

  it("redirects to / when there is no next", async () => {
    signedIn();
    renderGuard("/login");
    expect(await screen.findByText("home")).toBeInTheDocument();
  });

  it.each(["//evil.com", "https://evil.com", "%2F%5Cevil.com"])(
    "ignores unsafe next %s",
    async (next) => {
      signedIn();
      renderGuard(`/login?next=${next}`);
      expect(await screen.findByText("home")).toBeInTheDocument();
    },
  );
});
