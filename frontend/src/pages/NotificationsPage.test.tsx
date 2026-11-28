import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Notification } from "@/api/queries/notifications";
import { TooltipProvider } from "@/components/ui/tooltip";
import { note, pageOf } from "@/components/notifications/fixtures";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { NotificationsPage } from "./NotificationsPage";

function renderPage(route = "/notifications") {
  return renderWithProviders(
    <TooltipProvider>
      <NotificationsPage />
    </TooltipProvider>,
    { route },
  );
}

const READ = "2026-11-27T09:00:00Z";

/** Serves `unread` / `all` datasets, honouring unread, limit and offset. */
function serve(unread: Notification[], all: Notification[], seen?: URLSearchParams[]) {
  server.use(
    http.get("*/api/v1/notifications", ({ request }) => {
      const q = new URL(request.url).searchParams;
      seen?.push(q);
      const src = q.get("unread") === "true" ? unread : all;
      const limit = Number(q.get("limit"));
      const offset = Number(q.get("offset"));
      return HttpResponse.json(
        pageOf(src.slice(offset, offset + limit), src.length, offset, limit),
      );
    }),
  );
}

describe("NotificationsPage", () => {
  it("defaults to Unread when there are unread alerts and renders rows", async () => {
    serve([note(1)], [note(1), note(2, { read_at: READ, type: "restock" })]);
    renderPage();
    expect(screen.getByRole("heading", { name: "Alerts" })).toBeInTheDocument();
    const rows = await screen.findAllByRole("listitem");
    expect(rows).toHaveLength(1);
    expect(screen.getByRole("tab", { name: "Unread" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(within(rows[0]!).getByText("Unread")).toHaveClass("sr-only");
    expect(within(rows[0]!).getByText("Price drop")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("$29.99").tagName).toBe("STRONG");
    expect(within(rows[0]!).getByRole("link", { name: "Product 1" })).toHaveAttribute(
      "href",
      "/products/101",
    );
  });

  it("defaults to All when nothing is unread", async () => {
    serve([], [note(2, { read_at: READ, type: "restock" })]);
    renderPage();
    expect(await screen.findByText("Back in stock")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "All" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    const row = screen.getByRole("listitem");
    expect(row).toHaveClass("opacity-70");
    expect(within(row).queryByRole("button", { name: "Mark read" })).toBeNull();
  });

  it("switches tabs via the URL param and resets the page", async () => {
    const seen: URLSearchParams[] = [];
    const many = Array.from({ length: 45 }, (_, i) => note(i + 1));
    serve(many, many, seen);
    const user = userEvent.setup();
    renderPage("/notifications?tab=all&page=2");
    expect(await screen.findByText("Showing 21–40 of 45")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Unread" }));
    expect(await screen.findByText("Showing 1–20 of 45")).toBeInTheDocument();
    expect(seen.at(-1)?.get("unread")).toBe("true");
    expect(seen.at(-1)?.get("offset")).toBe("0");
  });

  it("paginates with the right offsets", async () => {
    const seen: URLSearchParams[] = [];
    const many = Array.from({ length: 45 }, (_, i) => note(i + 1));
    serve(many, many, seen);
    const user = userEvent.setup();
    renderPage("/notifications?tab=all");
    expect(await screen.findByText("Showing 1–20 of 45")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Showing 21–40 of 45")).toBeInTheDocument();
    expect(seen.some((q) => q.get("offset") === "20")).toBe(true);
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Showing 41–45 of 45")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Previous" }));
    expect(await screen.findByText("Showing 21–40 of 45")).toBeInTheDocument();
  });

  it("shows webhook statuses", async () => {
    serve(
      [],
      [
        note(1, { delivered: true, read_at: READ }),
        note(2, { delivery_error: "HTTP 500", read_at: READ }),
        note(3, { read_at: READ }),
      ],
    );
    const user = userEvent.setup();
    renderPage("/notifications?tab=all");
    const rows = await screen.findAllByRole("listitem");
    expect(within(rows[0]!).getByText("Delivered")).toBeInTheDocument();
    expect(within(rows[2]!).queryByText(/Delivered|Webhook failed/)).toBeNull();
    await user.hover(within(rows[1]!).getByText("Webhook failed"));
    expect((await screen.findAllByText("HTTP 500")).length).toBeGreaterThan(0);
  });

  it("shows the email status with the error in a tooltip", async () => {
    serve(
      [],
      [
        note(1, { email_status: "sent", read_at: READ }),
        note(2, { email_status: "failed", email_error: "SMTP down", read_at: READ }),
        note(3, {
          email_status: "skipped",
          email_error: "Email address not verified",
          read_at: READ,
        }),
        note(4, { read_at: READ }),
      ],
    );
    const user = userEvent.setup();
    renderPage("/notifications?tab=all");
    const rows = await screen.findAllByRole("listitem");
    expect(within(rows[0]!).getByText("Emailed")).toBeInTheDocument();
    expect(within(rows[2]!).getByText("Email skipped")).toBeInTheDocument();
    expect(within(rows[3]!).queryByText(/Email/)).toBeNull();
    await user.hover(within(rows[1]!).getByText("Email failed"));
    expect((await screen.findAllByText("SMTP down")).length).toBeGreaterThan(0);
  });

  it("shows the skip reason in a tooltip", async () => {
    serve(
      [],
      [
        note(1, {
          email_status: "skipped",
          email_error: "Email address not verified",
          read_at: READ,
        }),
      ],
    );
    const user = userEvent.setup();
    renderPage("/notifications?tab=all");
    await user.hover(await screen.findByText("Email skipped"));
    expect(
      (await screen.findAllByText("Email address not verified")).length,
    ).toBeGreaterThan(0);
  });

  it("shows the absolute time in a tooltip", async () => {
    serve([], [note(1, { read_at: READ })]);
    const user = userEvent.setup();
    renderPage("/notifications?tab=all");
    const row = await screen.findByRole("listitem");
    const time = row.querySelector("span[tabindex='0']") as HTMLElement;
    await user.hover(time);
    expect((await screen.findAllByText(/2026/)).length).toBeGreaterThan(0);
  });

  it("marks read optimistically", async () => {
    serve([note(1), note(2)], [note(1), note(2)]);
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.post("*/api/v1/notifications/:id/read", async () => {
        await gate;
        return HttpResponse.json(note(1, { read_at: READ }));
      }),
    );
    const user = userEvent.setup();
    renderPage("/notifications?tab=all");
    const rows = await screen.findAllByRole("listitem");
    await user.click(within(rows[0]!).getByRole("button", { name: "Mark read" }));
    await waitFor(() =>
      expect(
        within(screen.getAllByRole("listitem")[0]!).queryByText("Unread"),
      ).toBeNull(),
    );
    expect(screen.getAllByRole("listitem")[0]).toHaveClass("opacity-70");
    release();
  });

  it("rolls back when marking read fails", async () => {
    serve([note(1)], [note(1)]);
    server.use(
      http.post("*/api/v1/notifications/:id/read", () =>
        HttpResponse.json({ detail: "no" }, { status: 500 }),
      ),
    );
    // keep the refetch from erasing the rollback: server still reports unread
    const user = userEvent.setup();
    renderPage("/notifications?tab=all");
    await user.click(await screen.findByRole("button", { name: "Mark read" }));
    expect(await screen.findByRole("button", { name: "Mark read" })).toBeInTheDocument();
    expect(screen.getByRole("listitem")).not.toHaveClass("opacity-70");
  });

  it("shows empty states", async () => {
    serve([], []);
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText(/^No alerts yet/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Unread" }));
    expect(await screen.findByText("No unread alerts")).toBeInTheDocument();
  });

  it("shows an error card and retries", async () => {
    let fail = true;
    server.use(
      http.get("*/api/v1/notifications", () =>
        fail
          ? HttpResponse.json({ detail: "Server exploded" }, { status: 500 })
          : HttpResponse.json(pageOf([note(1)])),
      ),
    );
    const user = userEvent.setup();
    renderPage("/notifications?tab=all");
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load alerts");
    fail = false;
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("listitem")).toBeInTheDocument();
  });

  it("renders the message plain when the price is not in it", async () => {
    serve([], [note(1, { message: "Cheaper now", read_at: READ })]);
    renderPage("/notifications?tab=all");
    expect(await screen.findByText("Cheaper now")).toBeInTheDocument();
  });
});
