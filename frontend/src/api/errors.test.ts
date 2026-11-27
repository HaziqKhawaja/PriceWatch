import { NETWORK_ERROR_MESSAGE, parseApiError, parseApiErrorResponse } from "./errors";

describe("parseApiError", () => {
  it("handles string detail", () => {
    expect(parseApiError({ detail: "Bad credentials" }, 400)).toEqual({
      status: 400,
      message: "Bad credentials",
      fieldErrors: {},
    });
  });

  it("maps validation arrays to fieldErrors by last loc element", () => {
    const err = parseApiError(
      {
        detail: [
          { loc: ["body", "target_price"], msg: "must be > 0", type: "x" },
          { loc: ["body", "target_price"], msg: "second ignored", type: "x" },
          { loc: [], msg: "no field" },
          { msg: 5 },
        ],
      },
      422,
    );
    expect(err.status).toBe(422);
    expect(err.message).toBe("must be > 0");
    expect(err.fieldErrors).toEqual({ target_price: "must be > 0" });
  });

  it("handles empty validation array", () => {
    expect(parseApiError({ detail: [] }, 422).message).toBe("Request failed (422).");
  });

  it("reports network failures when no status", () => {
    const err = parseApiError(new TypeError("Failed to fetch"));
    expect(err).toEqual({ status: 0, message: NETWORK_ERROR_MESSAGE, fieldErrors: {} });
    expect(parseApiError(undefined, 0).message).toBe(NETWORK_ERROR_MESSAGE);
  });

  it("handles coded object detail (spec 16.7)", () => {
    expect(
      parseApiError({ detail: { code: "no_price", message: "No price found." } }, 400),
    ).toEqual({
      status: 400,
      message: "No price found.",
      fieldErrors: {},
      code: "no_price",
    });
  });

  it("keeps the message of an object detail without a code, and ignores one without a message", () => {
    expect(parseApiError({ detail: { message: "Only text" } }, 502)).toEqual({
      status: 502,
      message: "Only text",
      fieldErrors: {},
    });
    expect(parseApiError({ detail: { code: "x" } }, 404).message).toBe(
      "Request failed (404).",
    );
  });

  it("falls back for unknown bodies", () => {
    expect(parseApiError(null, 404).message).toBe("Request failed (404).");
    expect(parseApiError("oops", 500).message).toMatch(/went wrong/);
  });
});

describe("parseApiErrorResponse", () => {
  it("reads the JSON body", async () => {
    const res = new Response(JSON.stringify({ detail: "nope" }), { status: 409 });
    expect((await parseApiErrorResponse(res)).message).toBe("nope");
  });
  it("tolerates non-JSON bodies", async () => {
    const res = new Response("<html>", { status: 502 });
    expect((await parseApiErrorResponse(res)).status).toBe(502);
  });
});
