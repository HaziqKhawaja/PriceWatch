import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

/**
 * Baseline handlers that survive `server.resetHandlers()`. The notification bell
 * polls on every signed-in screen, so default it to an empty inbox; tests that
 * care override it with `server.use(...)`.
 */
export const defaultHandlers = [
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
