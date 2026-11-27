import { http, HttpResponse } from "msw";
import { server } from "@/test/server";
import { api, setUnauthorizedHandler } from "./client";

afterEach(() => {
  setUnauthorizedHandler(() => {});
  document.cookie = "pw_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
});

describe("api client middleware", () => {
  it("adds X-CSRF-Token only on unsafe methods", async () => {
    document.cookie = "pw_csrf=tok123; path=/";
    const seen: Record<string, string | null> = {};
    server.use(
      http.get("*/api/v1/auth/me", ({ request }) => {
        seen.GET = request.headers.get("x-csrf-token");
        return HttpResponse.json({ id: 1, email: "a@b.c" });
      }),
      http.post("*/api/v1/auth/logout", ({ request }) => {
        seen.POST = request.headers.get("x-csrf-token");
        return new HttpResponse(null, { status: 204 });
      }),
      http.delete("*/api/v1/watches/:id", ({ request }) => {
        seen.DELETE = request.headers.get("x-csrf-token");
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await api.GET("/api/v1/auth/me");
    await api.POST("/api/v1/auth/logout");
    await api.DELETE("/api/v1/watches/{watch_id}", { params: { path: { watch_id: 1 } } });
    expect(seen).toEqual({ GET: null, POST: "tok123", DELETE: "tok123" });
  });

  it("omits the header when there is no csrf cookie", async () => {
    let header: string | null = "unset";
    server.use(
      http.post("*/api/v1/auth/logout", ({ request }) => {
        header = request.headers.get("x-csrf-token");
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await api.POST("/api/v1/auth/logout");
    expect(header).toBeNull();
  });

  it("calls the unauthorized handler on 401", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    server.use(
      http.get("*/api/v1/watches", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    const { response } = await api.GET("/api/v1/watches");
    expect(response.status).toBe(401);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("does not call the handler for 401 from /auth/me", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    const { response } = await api.GET("/api/v1/auth/me");
    expect(response.status).toBe(401);
    expect(handler).not.toHaveBeenCalled();
  });

  it("does not call the handler for 401 from /auth/login", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    server.use(
      http.post("*/api/v1/auth/login", () =>
        HttpResponse.json({ detail: "bad" }, { status: 401 }),
      ),
    );
    await api.POST("/api/v1/auth/login", {
      body: { username: "a", password: "b" } as never,
    });
    expect(handler).not.toHaveBeenCalled();
  });

  it("does not call the handler for non-401 responses", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    server.use(
      http.get("*/api/v1/auth/me", () => HttpResponse.json({ id: 1, email: "a@b.c" })),
    );
    await api.GET("/api/v1/auth/me");
    expect(handler).not.toHaveBeenCalled();
  });
});
