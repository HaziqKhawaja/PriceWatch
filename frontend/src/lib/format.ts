import { format, formatDistanceStrict, type Locale } from "date-fns";
import { enUS } from "date-fns/locale";

const MINUS = "−";
const EMPTY = "—";

export type Currency = "USD" | "CAD";

const moneyFormatters: Record<Currency, Intl.NumberFormat> = {
  USD: new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }),
  CAD: new Intl.NumberFormat("en-US", { style: "currency", currency: "CAD" }),
};

/** Currency symbol as shown in prices: "$" for USD, "CA$" for CAD. */
export function currencyPrefix(currency: Currency = "USD"): string {
  return currency === "CAD" ? "CA$" : "$";
}

/** Format a Money value (2-decimal string from the API, or number) in the product's currency. */
export function formatMoney(
  value: string | number | null | undefined,
  currency: Currency = "USD",
): string {
  if (value === null || value === undefined || value === "") return EMPTY;
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) return EMPTY;
  return moneyFormatters[currency].format(n);
}

/** Format a percentage with one decimal, explicit sign and a true minus (U+2212). */
export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return EMPTY;
  const rounded = Math.abs(value).toFixed(1);
  if (Number(rounded) === 0) return `${rounded}%`;
  return `${value < 0 ? MINUS : "+"}${rounded}%`;
}

function parseDate(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

const SHORT_UNITS: Record<string, string> = {
  xSeconds: "s",
  xMinutes: "m",
  xHours: "h",
  xDays: "d",
  xMonths: "mo",
  xYears: "y",
};
const shortLocale: Locale = {
  ...enUS,
  formatDistance: (token, count) => `${count}${SHORT_UNITS[token] ?? ""}`,
};

/** "2h ago"; "just now" under a minute; "—" for null/invalid. */
export function formatRelativeTime(
  iso: string | null | undefined,
  now: Date = new Date(),
): string {
  const d = parseDate(iso);
  if (!d) return EMPTY;
  if (Math.abs(now.getTime() - d.getTime()) < 60_000) return "just now";
  return `${formatDistanceStrict(d, now, { locale: shortLocale })} ago`;
}

/** Countdown to a future time: "5h 03m 09s", "12m 05s", "42s"; null if past/invalid. */
export function formatCountdown(
  iso: string | null | undefined,
  now: Date = new Date(),
): string | null {
  const d = parseDate(iso);
  if (!d) return null;
  const total = Math.ceil((d.getTime() - now.getTime()) / 1000);
  if (total <= 0) return null;
  const days = Math.floor(total / 86_400);
  const h = Math.floor((total % 86_400) / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  if (days > 0) return `${days}d ${h}h ${pad(m)}m`;
  if (h > 0) return `${h}h ${pad(m)}m ${pad(s)}s`;
  if (m > 0) return `${m}m ${pad(s)}s`;
  return `${s}s`;
}

/** Absolute local date and time, e.g. "Nov 27, 2026, 8:00 AM". */
export function formatDateTime(iso: string | null | undefined): string {
  const d = parseDate(iso);
  return d ? format(d, "PPp") : EMPTY;
}

/**
 * Format a headline price with a currency-code suffix, e.g. "$39.99 CAD".
 * Used only for current-price displays; stats, targets and chart axes use formatMoney.
 */
export function formatPriceWithCode(
  value: string | number | null | undefined,
  currency: Currency = "USD",
): string {
  const formatted = formatMoney(value, "USD");
  return formatted === EMPTY ? EMPTY : `${formatted} ${currency}`;
}

export type PriceTone = "below" | "above" | "none";

/** Compare a price to the watch target: at/below → "below", above → "above", else "none". */
export function priceTone(
  price: string | number | null | undefined,
  target: string | number | null | undefined,
): PriceTone {
  if (price === null || price === undefined || price === "") return "none";
  if (target === null || target === undefined || target === "") return "none";
  const p = Number(price);
  const t = Number(target);
  if (!Number.isFinite(p) || !Number.isFinite(t)) return "none";
  return p <= t ? "below" : "above";
}
