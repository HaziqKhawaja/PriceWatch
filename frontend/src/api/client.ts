import createClient, { type Middleware } from "openapi-fetch";
import { getCsrfToken } from "@/lib/cookies";
import type { paths } from "./schema";

const UNSAFE_METHODS = new Set(["POST", "PATCH", "PUT", "DELETE"]);

type UnauthorizedHandler = () => void;

let unauthorizedHandler: UnauthorizedHandler = () => {};

/** AuthBridge wires this to queryClient.clear() + redirect to /login. */
export function setUnauthorizedHandler(fn: UnauthorizedHandler): void {
  unauthorizedHandler = fn;
}

/** 401s from login (bad credentials) and /auth/me (signed-out probe) are expected, not expiry. */
function isAuthProbe(url: string): boolean {
  const { pathname } = new URL(url);
  return pathname.endsWith("/auth/login") || pathname.endsWith("/auth/me");
}

export const csrfAndAuthMiddleware: Middleware = {
  onRequest({ request }) {
    if (UNSAFE_METHODS.has(request.method.toUpperCase())) {
      const token = getCsrfToken();
      if (token) request.headers.set("X-CSRF-Token", token);
    }
    return request;
  },
  onResponse({ request, response }) {
    if (response.status === 401 && !isAuthProbe(request.url)) {
      unauthorizedHandler();
    }
    return response;
  },
};

// The generated schema's paths already include the `/api/v1` prefix
// (e.g. "/api/v1/auth/me"), so baseUrl is just the (same) origin. An absolute
// origin is used because Node/undici Request (tests) can't parse relative URLs.
export const api = createClient<paths>({
  baseUrl: window.location.origin,
  // Resolve fetch lazily so test interceptors (MSW) installed after import apply.
  fetch: (request) => globalThis.fetch(request),
});
api.use(csrfAndAuthMiddleware);
