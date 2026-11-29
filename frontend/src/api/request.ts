import { parseApiError, type ApiError } from "./errors";

/** Thrown by `unwrap`; carries the parsed API error so React Query retry logic can read `status`. */
export class ApiRequestError extends Error implements ApiError {
  readonly status: number;
  readonly fieldErrors: Record<string, string>;
  readonly code?: string;
  readonly retryAfter?: number;
  readonly variants?: ApiError["variants"];

  constructor(error: ApiError) {
    super(error.message);
    this.name = "ApiRequestError";
    this.status = error.status;
    this.fieldErrors = error.fieldErrors;
    this.code = error.code;
    this.retryAfter = error.retryAfter;
    this.variants = error.variants;
  }
}

interface FetchResult<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/**
 * Await an openapi-fetch call and return its data, or throw ApiRequestError.
 * Network failures (fetch rejects) become status 0 with the network message.
 */
export async function unwrap<T>(call: Promise<FetchResult<T>>): Promise<T> {
  let result: FetchResult<T>;
  try {
    result = await call;
  } catch {
    throw new ApiRequestError(parseApiError(undefined, 0));
  }
  if (result.response.ok) return result.data as T;
  const parsed = parseApiError(result.error, result.response.status);
  const retryAfter = Number(result.response.headers.get("Retry-After"));
  throw new ApiRequestError(
    retryAfter > 0 && Number.isFinite(retryAfter) ? { ...parsed, retryAfter } : parsed,
  );
}

declare module "@tanstack/react-query" {
  interface Register {
    /** All query/mutation functions go through `unwrap`, so errors are ApiRequestError. */
    defaultError: ApiRequestError;
  }
}
