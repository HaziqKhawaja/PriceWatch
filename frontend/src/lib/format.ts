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
