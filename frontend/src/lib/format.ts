import { format, formatDistanceStrict, type Locale } from "date-fns";
import { enUS } from "date-fns/locale";

const MINUS = "−";
const EMPTY = "—";

const moneyFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

/** Format a Money value (2-decimal string from the API, or number) as USD. */
export function formatMoney(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return EMPTY;
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) return EMPTY;
  return moneyFormatter.format(n);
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

/** Absolute local date and time, e.g. "Nov 27, 2026, 8:00 AM". */
export function formatDateTime(iso: string | null | undefined): string {
  const d = parseDate(iso);
  return d ? format(d, "PPp") : EMPTY;
}
