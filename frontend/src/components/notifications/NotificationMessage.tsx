import { formatMoney } from "@/lib/format";

/** Message text with the price (when present in the message) in bold. */
export function NotificationMessage({
  message,
  price,
}: {
  message: string;
  price: string | null;
}) {
  const formatted = price ? formatMoney(price) : null;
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
