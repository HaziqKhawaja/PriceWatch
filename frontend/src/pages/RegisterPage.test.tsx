import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { RegisterPage } from "./RegisterPage";

function Where() {
  const location = useLocation();
  return <div data-testid="where">{location.pathname + location.search}</div>;
}

function renderPage(route = "/register") {
  return renderWithProviders(
    <Routes>
      <Route path="/register" element={<RegisterPage />} />
      <Route path="*" element={<Where />} />
    </Routes>,
    { route },
  );
}

const okRegister = () =>
  server.use(
    http.post("*/api/v1/auth/register", () =>
      HttpResponse.json({ id: 1, email: "a@b.co" }, { status: 201 }),
    ),
    http.post("*/api/v1/auth/login", () => HttpResponse.json({})),
    http.get("*/api/v1/auth/me", () => HttpResponse.json({ id: 1, email: "a@b.co" })),
  );

async function fill({
  email = "a@b.co",
  password = "secret123",
  confirm = "secret123",
} = {}) {
  const user = userEvent.setup();
  if (email) await user.type(screen.getByLabelText("Email"), email);
  if (password) await user.type(screen.getByLabelText("Password"), password);
  if (confirm) await user.type(screen.getByLabelText("Confirm password"), confirm);
  await user.click(screen.getByRole("button", { name: "Create account" }));
}

describe("RegisterPage", () => {
  it("renders fields with new-password autocomplete", () => {
    renderPage();
    expect(screen.getByLabelText("Password")).toHaveAttribute(
      "autocomplete",
      "new-password",
    );
    expect(screen.getByLabelText("Confirm password")).toHaveAttribute(
      "autocomplete",
      "new-password",
    );
  });

  it("validates empty submission and focuses the first invalid field", async () => {
    renderPage();
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(screen.getByLabelText("Email")).toHaveAccessibleDescription(
      "Enter your email",
    );
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription(
      "Password must be at least 8 characters",
    );
    expect(screen.getByLabelText("Email")).toHaveFocus();
  });

  it("rejects a password over 72 characters", async () => {
    renderPage();
    const long = "a".repeat(73);
    await fill({ password: long, confirm: long });
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription(
      "Password must be at most 72 characters",
    );
  });

  it("requires passwords to match", async () => {
    renderPage();
    await fill({ confirm: "different1" });
    const confirm = screen.getByLabelText("Confirm password");
    expect(confirm).toHaveAttribute("aria-invalid", "true");
    expect(confirm).toHaveAccessibleDescription("Passwords do not match");
    expect(confirm).toHaveFocus();
  });

  it("registers, logs in and goes to / by default", async () => {
    okRegister();
    renderPage();
    await fill();
    expect(await screen.findByTestId("where")).toHaveTextContent(/^\/$/);
  });

  it("sends only email and password and follows a safe next", async () => {
    okRegister();
    let body: unknown;
    server.use(
      http.post("*/api/v1/auth/register", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ id: 1, email: "a@b.co" }, { status: 201 });
      }),
    );
    renderPage("/register?next=%2Fnotifications");
    await fill();
    expect(await screen.findByTestId("where")).toHaveTextContent("/notifications");
    expect(body).toEqual({ email: "a@b.co", password: "secret123" });
  });

  it("ignores an unsafe next", async () => {
    okRegister();
    renderPage("/register?next=https%3A%2F%2Fevil.com");
    await fill();
    expect(await screen.findByTestId("where")).toHaveTextContent(/^\/$/);
  });

  it("shows a field error with a login link on 409", async () => {
    server.use(
      http.post("*/api/v1/auth/register", () =>
        HttpResponse.json({ detail: "REGISTER_USER_ALREADY_EXISTS" }, { status: 409 }),
      ),
    );
    renderPage("/register?next=%2Fproducts%2F3");
    await fill();
    const email = screen.getByLabelText("Email");
    await screen.findByText(/An account with this email already exists/);
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(email).toHaveAccessibleDescription(
      /An account with this email already exists/,
    );
    expect(email).toHaveFocus();
    expect(screen.getByRole("link", { name: "Log in instead" })).toHaveAttribute(
      "href",
      "/login?next=%2Fproducts%2F3",
    );
  });

  it("shows an alert for non-field errors", async () => {
    server.use(http.post("*/api/v1/auth/register", () => HttpResponse.error()));
    renderPage();
    await fill();
    expect(await screen.findByRole("alert")).toHaveTextContent(/can't reach the server/i);
  });

  it("shows the closed-registration message on 403", async () => {
    server.use(
      http.post("*/api/v1/auth/register", () =>
        HttpResponse.json({ detail: "Registration is closed" }, { status: 403 }),
      ),
    );
    renderPage();
    await fill();
    expect(await screen.findByRole("alert")).toHaveTextContent("Registration is closed");
  });

  it("shows the rate-limit message on 429", async () => {
    server.use(
      http.post("*/api/v1/auth/register", () =>
        HttpResponse.json(
          { detail: "Too many sign-up attempts. Try again in 1 minute." },
          { status: 429 },
        ),
      ),
    );
    renderPage();
    await fill();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many sign-up attempts. Try again in 1 minute.",
    );
  });

  it("maps server validation errors onto fields", async () => {
    server.use(
      http.post("*/api/v1/auth/register", () =>
        HttpResponse.json(
          { detail: [{ loc: ["body", "email"], msg: "Server says no" }] },
          { status: 422 },
        ),
      ),
    );
    renderPage();
    await fill();
    expect(await screen.findByText("Server says no")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveAttribute("aria-invalid", "true");
  });

  it("links to login preserving next", () => {
    renderPage("/register?next=%2Fproducts%2F3");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute(
      "href",
      "/login?next=%2Fproducts%2F3",
    );
  });
});
