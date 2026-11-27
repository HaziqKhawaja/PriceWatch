import { Link } from "react-router";
import { useNotifications } from "@/api/queries/notifications";
import { NotificationItem } from "./NotificationItem";
import { useOpenNotification } from "./useOpenNotification";

export function AlertStrip() {
  const { data, isError } = useNotifications({ unread: true, limit: 3 });
  const open = useOpenNotification();
  if (isError || !data || data.items.length === 0) return null;
  return (
    <section aria-label="Unread alerts" className="rounded-lg border bg-card p-2">
      <div className="flex items-center justify-between px-2 pb-1">
        <h2 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
          Unread alerts
        </h2>
        <Link to="/notifications" className="text-sm font-medium hover:underline">
          View all
        </Link>
      </div>
      <ul>
        {data.items.slice(0, 3).map((n) => (
          <li key={n.id}>
            <NotificationItem notification={n} onSelect={open} showTitle={false} />
          </li>
        ))}
      </ul>
    </section>
  );
}
