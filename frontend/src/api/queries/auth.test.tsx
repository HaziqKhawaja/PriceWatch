import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { ApiRequestError } from "@/api/request";
import { createTestQueryClient } from "@/test/utils";
import { server } from "@/test/server";
import {
  fetchMe,
  meQueryKey,
  useLogin,
  useLogout,
  useMe,
  useRegister,
  useSendVerificationEmail,
  useUnsubscribe,
  useVerifyEmail,
} from "./auth";

const user = { id: 1, email: "a@b.c" };

function setup() {
  const queryClient = createTestQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { queryClient, wrapper };
}

describe("fetchMe", () => {
  it("returns the user on 200", async () => {
    server.use(http.get("*/api/v1/auth/me", () => HttpResponse.json(user)));
    await expect(fetchMe()).resolves.toMatchObject(user);
  });

  it("returns null on 401", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    await expect(fetchMe()).resolves.toBeNull();
  });

  it("throws ApiRequestError on 500", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () => new HttpResponse(null, { status: 500 })),
    );
    await expect(fetchMe()).rejects.toMatchObject({ status: 500 });
  });
});

describe("useMe", () => {
  it("exposes null when signed out", async () => {
    server.use(
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useMe(), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toBeNull();
  });
});

describe("useLogin", () => {
  it("posts form-encoded credentials then stores the user", async () => {
    let body = "";
    let contentType: string | null = null;
    server.use(
      http.post("*/api/v1/auth/login", async ({ request }) => {
        contentType = request.headers.get("content-type");
        body = await request.text();
        return HttpResponse.json({});
      }),
      http.get("*/api/v1/auth/me", () => HttpResponse.json(user)),
    );
    const { queryClient, wrapper } = setup();
    const { result } = renderHook(() => useLogin(), { wrapper });
    await act(() =>
      result.current.mutateAsync({ email: "a@b.c", password: "secret123" }),
    );
    expect(contentType).toContain("application/x-www-form-urlencoded");
    const params = new URLSearchParams(body);
    expect(params.get("username")).toBe("a@b.c");
    expect(params.get("password")).toBe("secret123");
    expect(queryClient.getQueryData(meQueryKey)).toMatchObject(user);
  });

  it("rejects with a 401 ApiRequestError on bad credentials and leaves the cache alone", async () => {
    server.use(
      http.post("*/api/v1/auth/login", () =>
        HttpResponse.json({ detail: "LOGIN_BAD_CREDENTIALS" }, { status: 401 }),
      ),
    );
    const { queryClient, wrapper } = setup();
    const { result } = renderHook(() => useLogin(), { wrapper });
    const error = await act(() =>
      result.current
        .mutateAsync({ email: "a@b.c", password: "x" })
        .catch((e: unknown) => e),
    );
    expect(error).toBeInstanceOf(ApiRequestError);
    expect(error).toMatchObject({ status: 401 });
    expect(queryClient.getQueryData(meQueryKey)).toBeUndefined();
  });

  it("errors when the session cannot be read after login", async () => {
    server.use(
      http.post("*/api/v1/auth/login", () => HttpResponse.json({})),
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useLogin(), { wrapper });
    const error = await act(() =>
      result.current
        .mutateAsync({ email: "a@b.c", password: "x" })
        .catch((e: unknown) => e),
    );
    expect(error).toMatchObject({ status: 401 });
  });
});

describe("useRegister", () => {
  it("registers then logs in and stores the user", async () => {
    const calls: string[] = [];
    let registerBody: unknown;
    server.use(
      http.post("*/api/v1/auth/register", async ({ request }) => {
        calls.push("register");
        registerBody = await request.json();
        return HttpResponse.json(user, { status: 201 });
      }),
      http.post("*/api/v1/auth/login", () => {
        calls.push("login");
        return HttpResponse.json({});
      }),
      http.get("*/api/v1/auth/me", () => {
        calls.push("me");
        return HttpResponse.json(user);
      }),
    );
    const { queryClient, wrapper } = setup();
    const { result } = renderHook(() => useRegister(), { wrapper });
    await act(() =>
      result.current.mutateAsync({ email: "a@b.c", password: "secret123" }),
    );
    expect(calls).toEqual(["register", "login", "me"]);
    expect(registerBody).toEqual({ email: "a@b.c", password: "secret123" });
    expect(queryClient.getQueryData(meQueryKey)).toMatchObject(user);
  });

  it("surfaces a 409 ApiRequestError and does not log in", async () => {
    let loggedIn = false;
    server.use(
      http.post("*/api/v1/auth/register", () =>
        HttpResponse.json({ detail: "REGISTER_USER_ALREADY_EXISTS" }, { status: 409 }),
      ),
      http.post("*/api/v1/auth/login", () => {
        loggedIn = true;
        return HttpResponse.json({});
      }),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useRegister(), { wrapper });
    const error = await act(() =>
      result.current
        .mutateAsync({ email: "a@b.c", password: "secret123" })
        .catch((e: unknown) => e),
    );
    expect(error).toBeInstanceOf(ApiRequestError);
    expect(error).toMatchObject({ status: 409 });
    expect(loggedIn).toBe(false);
  });
});

describe("useLogout", () => {
  it("clears the cache and sets me to null", async () => {
    server.use(
      http.post("*/api/v1/auth/logout", () => new HttpResponse(null, { status: 204 })),
    );
    const { queryClient, wrapper } = setup();
    queryClient.setQueryData(meQueryKey, user);
    queryClient.setQueryData(["watches"], [1]);
    const { result } = renderHook(() => useLogout(), { wrapper });
    await act(() => result.current.mutateAsync());
    expect(queryClient.getQueryData(meQueryKey)).toBeNull();
    expect(queryClient.getQueryData(["watches"])).toBeUndefined();
  });

  it("clears the cache even when the request fails", async () => {
    server.use(
      http.post("*/api/v1/auth/logout", () => new HttpResponse(null, { status: 500 })),
    );
    const { queryClient, wrapper } = setup();
    queryClient.setQueryData(meQueryKey, user);
    queryClient.setQueryData(["watches"], [1]);
    const { result } = renderHook(() => useLogout(), { wrapper });
    await act(() => result.current.mutateAsync().catch(() => undefined));
    expect(queryClient.getQueryData(meQueryKey)).toBeNull();
    expect(queryClient.getQueryData(["watches"])).toBeUndefined();
  });
});

describe("useSendVerificationEmail", () => {
  it("posts with the CSRF header and resolves on 204", async () => {
    document.cookie = "pw_csrf=tok; path=/";
    let csrf: string | null = null;
    server.use(
      http.post("*/api/v1/auth/verify-email/send", ({ request }) => {
        csrf = request.headers.get("x-csrf-token");
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useSendVerificationEmail(), { wrapper });
    await act(() => result.current.mutateAsync());
    expect(csrf).toBe("tok");
    document.cookie = "pw_csrf=; max-age=0; path=/";
  });

  it.each([409, 429, 502, 503])("surfaces the server detail on %i", async (status) => {
    server.use(
      http.post("*/api/v1/auth/verify-email/send", () =>
        HttpResponse.json({ detail: `detail ${status}` }, { status }),
      ),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useSendVerificationEmail(), { wrapper });
    const error = await act(() => result.current.mutateAsync().catch((e: unknown) => e));
    expect(error).toMatchObject({ status, message: `detail ${status}` });
  });
});

describe("useVerifyEmail", () => {
  it("posts the token and invalidates me on success", async () => {
    let body: unknown;
    server.use(
      http.post("*/api/v1/auth/verify-email", async ({ request }) => {
        body = await request.json();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { queryClient, wrapper } = setup();
    queryClient.setQueryData(meQueryKey, user);
    const { result } = renderHook(() => useVerifyEmail(), { wrapper });
    await act(() => result.current.mutateAsync("abc"));
    expect(body).toEqual({ token: "abc" });
    expect(queryClient.getQueryState(meQueryKey)?.isInvalidated).toBe(true);
  });

  it("rejects with the detail on 400 and leaves me alone", async () => {
    server.use(
      http.post("*/api/v1/auth/verify-email", () =>
        HttpResponse.json(
          { detail: "This verification link is invalid or has expired." },
          { status: 400 },
        ),
      ),
    );
    const { queryClient, wrapper } = setup();
    queryClient.setQueryData(meQueryKey, user);
    const { result } = renderHook(() => useVerifyEmail(), { wrapper });
    const error = await act(() =>
      result.current.mutateAsync("bad").catch((e: unknown) => e),
    );
    expect(error).toMatchObject({
      status: 400,
      message: "This verification link is invalid or has expired.",
    });
    expect(queryClient.getQueryState(meQueryKey)?.isInvalidated).toBe(false);
  });
});

describe("useUnsubscribe", () => {
  it("posts the token as a query param and returns the product title", async () => {
    let token: string | null = null;
    server.use(
      http.post("*/api/v1/email/unsubscribe", ({ request }) => {
        token = new URL(request.url).searchParams.get("token");
        return HttpResponse.json({ product_title: "Kettle" });
      }),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useUnsubscribe(), { wrapper });
    await expect(act(() => result.current.mutateAsync("tk"))).resolves.toEqual({
      product_title: "Kettle",
    });
    expect(token).toBe("tk");
  });

  it("rejects on 400", async () => {
    server.use(
      http.post("*/api/v1/email/unsubscribe", () =>
        HttpResponse.json(
          { detail: "This unsubscribe link is invalid." },
          { status: 400 },
        ),
      ),
    );
    const { wrapper } = setup();
    const { result } = renderHook(() => useUnsubscribe(), { wrapper });
    const error = await act(() =>
      result.current.mutateAsync("x").catch((e: unknown) => e),
    );
    expect(error).toMatchObject({ status: 400 });
  });
});
