import type { components } from "./schema";

export type VariantChoices = components["schemas"]["VariantChoices"];

export const NETWORK_ERROR_MESSAGE =
  "Can't reach the server. Check your connection and try again.";

export interface ApiError {
  status: number;
  message: string;
  fieldErrors: Record<string, string>;
  /** Machine-readable code from a coded `{detail: {code, message}}` error (spec 16.7). */
  code?: string;
  /** Seconds from a `Retry-After` header (429s), when present. */
  retryAfter?: number;
  /** Variants to pick from, on a 400 `variant_required` (SPEC 20.9). */
  variants?: VariantChoices;
}

interface ValidationItem {
  loc?: unknown;
  msg?: unknown;
}

function isVariantChoices(value: unknown): value is VariantChoices {
  return (
    typeof value === "object" &&
    value !== null &&
    Array.isArray((value as { variants?: unknown }).variants) &&
    Array.isArray((value as { options?: unknown }).options)
  );
}

function fallbackMessage(status: number): string {
  return status >= 500
    ? "Something went wrong on our side. Please try again."
    : `Request failed (${status}).`;
}

/**
 * Normalise an error into { status, message, fieldErrors, code? } (spec 5.6).
 * `error` is the parsed body from openapi-fetch (`{detail: string | {code, message} | [...]}`),
 * a thrown error (network failure, status 0), or anything else.
 */
export function parseApiError(error: unknown, status?: number): ApiError {
  if (status === undefined || status === 0) {
    return { status: 0, message: NETWORK_ERROR_MESSAGE, fieldErrors: {} };
  }
  const code = status;
  const detail =
    typeof error === "object" && error !== null
      ? (error as { detail?: unknown }).detail
      : undefined;

  if (typeof detail === "string") {
    return { status: code, message: detail, fieldErrors: {} };
  }

  if (typeof detail === "object" && detail !== null && !Array.isArray(detail)) {
    const {
      code: errCode,
      message,
      variants,
    } = detail as { code?: unknown; message?: unknown; variants?: unknown };
    if (typeof message === "string" && message !== "") {
      return {
        status: code,
        message,
        fieldErrors: {},
        ...(typeof errCode === "string" ? { code: errCode } : {}),
        ...(isVariantChoices(variants) ? { variants } : {}),
      };
    }
  }

  if (Array.isArray(detail)) {
    const fieldErrors: Record<string, string> = {};
    const messages: string[] = [];
    for (const item of detail as ValidationItem[]) {
      // Pydantic prefixes custom validator errors with "Value error, ".
      const msg =
        typeof item?.msg === "string"
          ? item.msg.replace(/^Value error, /, "")
          : "Invalid value";
      messages.push(msg);
      const loc = Array.isArray(item?.loc) ? item.loc : [];
      const field = loc.length > 0 ? String(loc[loc.length - 1]) : null;
      if (field !== null && !(field in fieldErrors)) fieldErrors[field] = msg;
    }
    return {
      status: code,
      message: messages[0] ?? fallbackMessage(code),
      fieldErrors,
    };
  }

  return { status: code, message: fallbackMessage(code), fieldErrors: {} };
}

/** Parse an error from a raw fetch Response (reads the JSON body if present). */
export async function parseApiErrorResponse(response: Response): Promise<ApiError> {
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    body = undefined;
  }
  return parseApiError(body, response.status);
}
