import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

/**
 * Baseline handlers that survive `server.resetHandlers()`. The notification bell
 * polls on every signed-in screen, so default it to an empty inbox; tests that
 * care override it with `server.use(...)`.
 */
export const defaultHandlers = [
  // Signed out unless a test serves a user: components reading useMe() must not hit an unhandled request.
  http.get("*/api/v1/auth/me", () =>
    HttpResponse.json({ detail: "Not authenticated" }, { status: 401 }),
  ),
  // Typing 2+ non-URL characters in the Browse tab queries suggestions; default to none.
  http.get("*/api/v1/discover/suggest", () =>
    HttpResponse.json({ suggestions: [], provider: "none" }),
  ),
  http.get("*/api/v1/notifications", ({ request }) => {
    const params = new URL(request.url).searchParams;
    return HttpResponse.json({
      items: [],
      total: 0,
      limit: Number(params.get("limit") ?? 50),
      offset: Number(params.get("offset") ?? 0),
    });
  }),
];

export const server = setupServer(...defaultHandlers);
