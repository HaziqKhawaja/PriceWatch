import { formatMoney, type Currency } from "@/lib/format";

/** Message text with the price (when present in the message) in bold. */
export function NotificationMessage({
  message,
  price,
  currency = "USD",
}: {
  message: string;
  price: string | null;
  currency?: Currency;
}) {
  const formatted = price ? formatMoney(price, currency) : null;
  const idx = formatted ? message.indexOf(formatted) : -1;
  if (!formatted || idx < 0) return <>{message}</>;
  return (
    <>
      {message.slice(0, idx)}
      <strong className="tabular font-semibold">{formatted}</strong>
      {message.slice(idx + formatted.length)}
    </>
  );
}
