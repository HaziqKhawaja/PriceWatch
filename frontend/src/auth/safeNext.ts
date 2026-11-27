// eslint-disable-next-line no-control-regex
const CONTROL_CHARS = /[\u0000-\u001f\u007f]/;

/**
 * Validate a post-login redirect target. Only same-origin absolute paths are
 * allowed; anything else (protocol-relative, backslash tricks, absolute URLs,
 * control characters) falls back to "/" to prevent open redirects.
 */
export function safeNext(raw: string | null | undefined): string {
  if (!raw) return "/";
  if (!raw.startsWith("/")) return "/";
  if (raw.startsWith("//") || raw.startsWith("/\\")) return "/";
  if (raw.includes("\\")) return "/";
  if (CONTROL_CHARS.test(raw)) return "/";
  return raw;
}

/** Query string carrying a raw `next` value over to the other auth page. */
export function nextQuery(next: string | null): string {
  return next ? `?next=${encodeURIComponent(next)}` : "";
}
