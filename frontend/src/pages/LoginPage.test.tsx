import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { LoginPage } from "./LoginPage";

function Where() {
  const location = useLocation();
  return <div data-testid="where">{location.pathname + location.search}</div>;
}

function renderPage(route = "/login") {
  return renderWithProviders(
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="*" element={<Where />} />
    </Routes>,
    { route },
  );
}

const okLogin = () =>
  server.use(
    http.post("*/api/v1/auth/login", () => HttpResponse.json({})),
    http.get("*/api/v1/auth/me", () => HttpResponse.json({ id: 1, email: "a@b.co" })),
  );

async function fill(email = "a@b.co", password = "secret123") {
  const user = userEvent.setup();
  if (email) await user.type(screen.getByLabelText("Email"), email);
  if (password) await user.type(screen.getByLabelText("Password"), password);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  return user;
}

describe("LoginPage", () => {
  it("renders labelled fields with proper autocomplete", () => {
    renderPage();
    expect(screen.getByText("PriceWatch")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveAttribute("type", "email");
    expect(screen.getByLabelText("Email")).toHaveAttribute("autocomplete", "email");
    expect(screen.getByLabelText("Password")).toHaveAttribute(
      "autocomplete",
      "current-password",
    );
  });

  it("validates required fields, links errors and focuses the first invalid field", async () => {
    renderPage();
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    const email = screen.getByLabelText("Email");
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(email).toHaveAccessibleDescription("Enter your email");
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription(
      "Enter your password",
    );
    expect(email).toHaveFocus();
  });

  it("rejects a malformed email", async () => {
    renderPage();
    await fill("not-an-email", "x");
    expect(screen.getByLabelText("Email")).toHaveAccessibleDescription(
      "Enter a valid email address",
    );
  });

  it("logs in and goes to / by default", async () => {
    okLogin();
    renderPage();
    await fill();
    expect(await screen.findByTestId("where")).toHaveTextContent("/");
  });

  it("follows a safe next target", async () => {
    okLogin();
    renderPage("/login?next=%2Fproducts%2F3");
    await fill();
    expect(await screen.findByTestId("where")).toHaveTextContent("/products/3");
  });

  it("ignores an unsafe next target", async () => {
    okLogin();
    renderPage("/login?next=%2F%2Fevil.com");
    await fill();
    expect(await screen.findByTestId("where")).toHaveTextContent(/^\/$/);
  });

  it("shows an alert on 401 and stays on the page", async () => {
    server.use(
      http.post("*/api/v1/auth/login", () =>
        HttpResponse.json({ detail: "LOGIN_BAD_CREDENTIALS" }, { status: 401 }),
      ),
    );
    renderPage();
    await fill();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Incorrect email or password",
    );
    expect(screen.queryByTestId("where")).not.toBeInTheDocument();
  });

  it("shows the rate-limit message on 429", async () => {
    server.use(
      http.post("*/api/v1/auth/login", () =>
        HttpResponse.json(
          { detail: "Too many login attempts. Try again in 12 minutes." },
          { status: 429 },
        ),
      ),
    );
    renderPage();
    await fill();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many login attempts. Try again in 12 minutes.",
    );
  });

  it("shows the message for other errors", async () => {
    server.use(http.post("*/api/v1/auth/login", () => HttpResponse.error()));
    renderPage();
    await fill();
    expect(await screen.findByRole("alert")).toHaveTextContent(/can't reach the server/i);
  });

  it("maps server field errors onto fields", async () => {
    server.use(
      http.post("*/api/v1/auth/login", () =>
        HttpResponse.json(
          {
            detail: [
              { loc: ["body", "username"], msg: "x" },
              { loc: ["body", "password"], msg: "Too short" },
            ],
          },
          { status: 422 },
        ),
      ),
    );
    renderPage();
    await fill();
    expect(await screen.findByText("Too short")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
  });

  it("disables submit with a spinner while pending", async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.post("*/api/v1/auth/login", async () => {
        await gate;
        return HttpResponse.json({});
      }),
      http.get("*/api/v1/auth/me", () => HttpResponse.json({ id: 1, email: "a@b.co" })),
    );
    renderPage();
    await fill();
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeDisabled();
    release();
    await screen.findByTestId("where");
  });

  it("links to register preserving next", () => {
    renderPage("/login?next=%2Fproducts%2F3");
    expect(screen.getByRole("link", { name: "Create one" })).toHaveAttribute(
      "href",
      "/register?next=%2Fproducts%2F3",
    );
  });

  it("links to plain register without next", () => {
    renderPage();
    expect(screen.getByRole("link", { name: "Create one" })).toHaveAttribute(
      "href",
      "/register",
    );
  });
});
