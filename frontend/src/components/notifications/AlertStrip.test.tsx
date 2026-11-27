import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { AlertStrip } from "./AlertStrip";
import { note, pageOf } from "./fixtures";

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}

function renderStrip() {
  return renderWithProviders(
    <>
      <AlertStrip />
      <Routes>
        <Route path="*" element={<Where />} />
      </Routes>
    </>,
  );
}

describe("AlertStrip", () => {
  it("shows the unread alerts and a view-all link", async () => {
    let limit = "";
    server.use(
      http.get("*/api/v1/notifications", ({ request }) => {
        limit = new URL(request.url).searchParams.get("limit") ?? "";
        return HttpResponse.json(pageOf([note(1), note(2), note(3)], 5, 0, 3));
      }),
    );
    renderStrip();
    expect(await screen.findByRole("region", { name: "Unread alerts" })).toBeVisible();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(limit).toBe("3");
    expect(screen.getByRole("link", { name: "View all" })).toHaveAttribute(
      "href",
      "/notifications",
    );
  });

  it("renders nothing when there are no unread alerts", async () => {
    server.use(http.get("*/api/v1/notifications", () => HttpResponse.json(pageOf([]))));
    const { container } = renderStrip();
    await waitFor(() => expect(screen.getByTestId("where")).toBeInTheDocument());
    await new Promise((r) => setTimeout(r, 30));
    expect(container.querySelector("section")).toBeNull();
  });

  it("renders nothing on error", async () => {
    server.use(
      http.get("*/api/v1/notifications", () =>
        HttpResponse.json({ detail: "x" }, { status: 500 }),
      ),
    );
    renderStrip();
    await new Promise((r) => setTimeout(r, 30));
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
  });

  it("marks read and navigates on click", async () => {
    const marked = vi.fn();
    server.use(
      http.get("*/api/v1/notifications", () =>
        HttpResponse.json(pageOf([note(1)], 1, 0, 3)),
      ),
      http.post("*/api/v1/notifications/:id/read", ({ params }) => {
        marked(params.id);
        return HttpResponse.json(note(1, { read_at: "2026-11-27T09:00:00Z" }));
      }),
    );
    const user = userEvent.setup();
    renderStrip();
    await user.click(await screen.findByRole("button", { name: /Dropped to/ }));
    await waitFor(() => expect(marked).toHaveBeenCalledWith("1"));
    expect(await screen.findByTestId("where")).toHaveTextContent("/products/101");
  });
});
