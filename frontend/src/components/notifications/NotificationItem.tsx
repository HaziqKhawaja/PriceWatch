import type { Notification } from "@/api/queries/notifications";
import { formatRelativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { NotificationMessage } from "./NotificationMessage";
import { notificationPresentation } from "./notificationType";

/** Compact clickable alert row used by the bell popover and the watchlist strip. */
export function NotificationItem({
  notification: n,
  onSelect,
  showTitle = true,
  className,
}: {
  notification: Notification;
  onSelect: (n: Notification) => void;
  showTitle?: boolean;
  className?: string;
}) {
  const { Icon, className: iconClass, label } = notificationPresentation(n.type);
  return (
    <button
      type="button"
      onClick={() => onSelect(n)}
      className={cn(
        "flex w-full items-start gap-3 rounded-md px-2 py-2 text-left text-sm hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        className,
      )}
    >
      <Icon aria-hidden="true" className={cn("mt-0.5 h-4 w-4 shrink-0", iconClass)} />
      <span className="sr-only">{label}: </span>
      <span className="min-w-0 flex-1">
        <span className="block">
          <NotificationMessage
            message={n.message}
            price={n.price}
            currency={n.currency}
          />
        </span>
        {showTitle && (
          <span className="block truncate text-xs text-muted-foreground">
            {n.product_title}
          </span>
        )}
      </span>
      <span className="shrink-0 text-xs text-muted-foreground">
        {formatRelativeTime(n.created_at)}
      </span>
    </button>
  );
}
