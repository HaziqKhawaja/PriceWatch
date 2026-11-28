import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { emptyNotificationsHandler } from "@/components/notifications/fixtures";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { AddProductDialogContext } from "@/components/products/add-product-context";
import { AppShell } from "./AppShell";
import { Sidebar } from "./Sidebar";
import { ThemeToggle } from "./ThemeToggle";
import { UserMenu } from "./UserMenu";

const user = {
  id: 1,
  email: "ada@example.com",
  role: "user",
  created_at: "2026-01-01T00:00:00Z",
};

function mockMe() {
  server.use(http.get("*/api/v1/auth/me", () => HttpResponse.json(user)));
}

function mockLogout(status = 204) {
  let called = false;
  server.use(
    http.post("*/api/v1/auth/logout", () => {
      called = true;
      return new HttpResponse(null, { status });
    }),
  );
  return () => called;
}

function Where() {
  const loc = useLocation();
  return <div data-testid="where">{loc.pathname}</div>;
}

const openAddProduct = vi.fn();

beforeEach(() => server.use(emptyNotificationsHandler()));

function shellRoutes() {
  return (
    <AddProductDialogContext.Provider value={{ open: openAddProduct }}>
      <Routes>
        <Route path="/login" element={<Where />} />
        <Route element={<AppShell />}>
          <Route index element={<h2>Home content</h2>} />
          <Route path="notifications" element={<h2>Alerts content</h2>} />
        </Route>
      </Routes>
    </AddProductDialogContext.Provider>
  );
}

describe("Sidebar", () => {
  it("shows links, active state and email", async () => {
    mockMe();
    renderWithProviders(
      <Routes>
        <Route path="*" element={<Sidebar />} />
      </Routes>,
      { route: "/notifications" },
    );
    expect(await screen.findByText("ada@example.com")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Watchlist" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Watchlist" })).not.toHaveAttribute(
      "aria-current",
    );
    expect(screen.getByRole("link", { name: "Alerts" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("logs out and navigates to /login", async () => {
    mockMe();
    const called = mockLogout();
    renderWithProviders(
      <Routes>
        <Route path="/login" element={<Where />} />
        <Route path="*" element={<Sidebar />} />
      </Routes>,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Log out" }));
    expect(await screen.findByTestId("where")).toHaveTextContent("/login");
    expect(called()).toBe(true);
  });

  it("still navigates to /login when logout request fails", async () => {
    mockMe();
    mockLogout(500);
    renderWithProviders(
      <Routes>
        <Route path="/login" element={<Where />} />
        <Route path="*" element={<Sidebar />} />
      </Routes>,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Log out" }));
    expect(await screen.findByTestId("where")).toHaveTextContent("/login");
  });
});

describe("AppShell", () => {
  it("renders the outlet and opens/closes the mobile navigation", async () => {
    mockMe();
    renderWithProviders(shellRoutes());
    expect(screen.getByText("Home content")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Open navigation" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("link", { name: "Alerts" }));
    expect(await screen.findByText("Alerts content")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("has no add product button in the top bar", async () => {
    mockMe();
    renderWithProviders(shellRoutes());
    await screen.findByRole("navigation", { name: "Main" });
    expect(screen.queryByRole("button", { name: "Add product" })).not.toBeInTheDocument();
    expect(openAddProduct).not.toHaveBeenCalled();
  });

  it("closes the sheet with the close button", async () => {
    mockMe();
    renderWithProviders(shellRoutes());
    await userEvent.click(screen.getByRole("button", { name: "Open navigation" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});

describe("ThemeToggle", () => {
  it("selecting Dark sets the theme", async () => {
    renderWithProviders(<ThemeToggle />);
    await userEvent.click(screen.getByRole("button", { name: "Change theme" }));
    await userEvent.click(await screen.findByRole("menuitemradio", { name: "Dark" }));
    expect(localStorage.getItem("pw-theme")).toBe("dark");
    expect(document.documentElement).toHaveClass("dark");
  });
});

describe("UserMenu", () => {
  it("shows the email and logs out", async () => {
    mockMe();
    const called = mockLogout();
    renderWithProviders(
      <Routes>
        <Route path="/login" element={<Where />} />
        <Route path="*" element={<UserMenu />} />
      </Routes>,
    );
    await screen.findByText("A");
    await userEvent.click(screen.getByRole("button", { name: "Account menu" }));
    expect(await screen.findByText("ada@example.com")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("menuitem", { name: "Log out" }));
    expect(await screen.findByTestId("where")).toHaveTextContent("/login");
    expect(called()).toBe(true);
  });
});
