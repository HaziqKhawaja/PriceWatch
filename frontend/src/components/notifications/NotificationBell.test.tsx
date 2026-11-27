import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { notificationKeys } from "@/api/queries/notifications";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { NotificationBell } from "./NotificationBell";
import { note, pageOf } from "./fixtures";

const toastMock = vi.hoisted(() => vi.fn());
vi.mock("sonner", () => ({ toast: toastMock, Toaster: () => null }));

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}

function renderBell() {
  return renderWithProviders(
    <>
      <NotificationBell />
      <Routes>
        <Route path="*" element={<Where />} />
      </Routes>
    </>,
  );
}

/** Unread-count and list requests are told apart by `limit`. */
function serve(total: number, items = [note(1), note(2)]) {
  server.use(
    http.get("*/api/v1/notifications", ({ request }) => {
      const limit = Number(new URL(request.url).searchParams.get("limit"));
      return HttpResponse.json(
        pageOf(limit === 1 ? items.slice(0, 1) : items, total, 0, limit),
      );
    }),
  );
}

beforeEach(() => vi.clearAllMocks());

describe("NotificationBell", () => {
  it("shows the unread badge and aria-label", async () => {
    serve(3);
    renderBell();
    expect(await screen.findByRole("button", { name: "Alerts, 3 unread" })).toBeVisible();
    expect(screen.getByText("3")).toBeInTheDocument();
  });

  it("caps the badge at 99+", async () => {
    serve(150);
    renderBell();
    expect(await screen.findByText("99+")).toBeInTheDocument();
  });

  it("has no badge when nothing is unread", async () => {
    serve(0, []);
    renderBell();
    const btn = await screen.findByRole("button", { name: "Alerts" });
    expect(btn).toHaveTextContent("");
  });

  it("lists unread alerts, marks read and navigates on click", async () => {
    serve(2);
    const marked = vi.fn();
    server.use(
      http.post("*/api/v1/notifications/:id/read", ({ params }) => {
        marked(params.id);
        return HttpResponse.json(note(1, { read_at: "2026-11-27T09:00:00Z" }));
      }),
    );
    const user = userEvent.setup();
    renderBell();
    await user.click(await screen.findByRole("button", { name: "Alerts, 2 unread" }));
    const item = await screen.findByRole("button", {
      name: /Dropped to \$29.99 on item 1/,
    });
    expect(screen.getByText("Product 2")).toBeInTheDocument();
    await user.click(item);
    await waitFor(() => expect(marked).toHaveBeenCalledWith("1"));
    expect(await screen.findByTestId("where")).toHaveTextContent("/products/101");
    expect(screen.queryByRole("heading", { name: "Alerts" })).not.toBeInTheDocument();
  });

  it("shows the empty state and links to all alerts", async () => {
    serve(0, []);
    const user = userEvent.setup();
    renderBell();
    await user.click(await screen.findByRole("button", { name: "Alerts" }));
    expect(await screen.findByText("You're all caught up.")).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "View all alerts" }));
    expect(await screen.findByTestId("where")).toHaveTextContent("/notifications");
  });

  it("shows an error message when the list fails", async () => {
    server.use(
      http.get("*/api/v1/notifications", ({ request }) =>
        new URL(request.url).searchParams.get("limit") === "1"
          ? HttpResponse.json(pageOf([note(1)], 1, 0, 1))
          : HttpResponse.json({ detail: "boom" }, { status: 500 }),
      ),
    );
    const user = userEvent.setup();
    renderBell();
    await user.click(await screen.findByRole("button", { name: "Alerts, 1 unread" }));
    expect(await screen.findByText("Couldn't load alerts.")).toBeInTheDocument();
  });

  describe("new alert toasts", () => {
    async function refetch(
      queryClient: ReturnType<typeof renderBell>["queryClient"],
      total: number,
      items: ReturnType<typeof note>[],
    ) {
      serve(total, items);
      await queryClient.refetchQueries({ queryKey: notificationKeys.unreadCount });
    }

    it("does not toast on first load, toasts the message for +1", async () => {
      serve(1, [note(1)]);
      const { queryClient } = renderBell();
      await screen.findByRole("button", { name: "Alerts, 1 unread" });
      expect(toastMock).not.toHaveBeenCalled();
      await refetch(queryClient, 2, [note(9, { message: "Fresh drop" })]);
      await waitFor(() =>
        expect(toastMock).toHaveBeenCalledWith("New alert: Fresh drop"),
      );
      expect(toastMock).toHaveBeenCalledTimes(1);
    });

    it("toasts a count for multiple, stays silent on decrease", async () => {
      serve(1, [note(1)]);
      const { queryClient } = renderBell();
      await screen.findByRole("button", { name: "Alerts, 1 unread" });
      await refetch(queryClient, 4, [note(5)]);
      await waitFor(() => expect(toastMock).toHaveBeenCalledWith("3 new alerts"));
      await refetch(queryClient, 2, [note(5)]);
      await screen.findByRole("button", { name: "Alerts, 2 unread" });
      expect(toastMock).toHaveBeenCalledTimes(1);
    });
  });
});
