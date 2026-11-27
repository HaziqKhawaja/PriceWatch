import { http, HttpResponse } from "msw";
import { server } from "@/test/server";
import { api } from "./client";
import { NETWORK_ERROR_MESSAGE } from "./errors";
import { ApiRequestError, unwrap } from "./request";

describe("unwrap", () => {
  it("returns data on success", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () => HttpResponse.json({ id: 1, email: "a@b.c" })),
    );
    await expect(unwrap(api.GET("/api/v1/auth/me"))).resolves.toMatchObject({ id: 1 });
  });

  it("throws ApiRequestError with status and message on an error response", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ detail: "nope" }, { status: 403 }),
      ),
    );
    const error = await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiRequestError);
    expect(error).toMatchObject({ status: 403, message: "nope", fieldErrors: {} });
  });

  it("maps validation details to fieldErrors", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json(
          { detail: [{ loc: ["body", "email"], msg: "bad email" }] },
          { status: 422 },
        ),
      ),
    );
    const error = await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e);
    expect(error).toMatchObject({ status: 422, fieldErrors: { email: "bad email" } });
  });

  it("turns a network failure into status 0", async () => {
    server.use(http.get("*/api/v1/auth/me", () => HttpResponse.error()));
    const error = await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiRequestError);
    expect(error).toMatchObject({ status: 0, message: NETWORK_ERROR_MESSAGE });
  });
});
