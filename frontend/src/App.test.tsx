import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { App } from "./App";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";

describe("App placeholder", () => {
  it("shows signed in user", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () => HttpResponse.json({ id: 1, email: "me@x.com" })),
    );
    renderWithProviders(<App />);
    expect(await screen.findByText(/signed in as me@x\.com/)).toBeInTheDocument();
  });

  it("shows not signed in on 401", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ detail: "no" }, { status: 401 }),
      ),
    );
    renderWithProviders(<App />);
    expect(await screen.findByText(/API reachable . not signed in/)).toBeInTheDocument();
  });

  it("shows unreachable on 5xx", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () => new HttpResponse(null, { status: 502 })),
    );
    renderWithProviders(<App />);
    expect(await screen.findByText("API unreachable")).toBeInTheDocument();
  });

  it("shows unreachable on network error", async () => {
    server.use(http.get("*/api/v1/auth/me", () => HttpResponse.error()));
    renderWithProviders(<App />);
    expect(await screen.findByText("API unreachable")).toBeInTheDocument();
  });

  it("cycles the theme", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ detail: "n" }, { status: 401 }),
      ),
    );
    renderWithProviders(<App />);
    const btn = screen.getByRole("button", { name: /theme: system/i });
    await userEvent.click(btn); // system -> light
    expect(localStorage.getItem("pw-theme")).toBe("light");
    await userEvent.click(screen.getByRole("button", { name: /theme: light/i }));
    expect(localStorage.getItem("pw-theme")).toBe("dark");
    expect(document.documentElement).toHaveClass("dark");
  });
});
