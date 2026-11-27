import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";
import { Bell } from "lucide-react";
import { useNotifications, useUnreadCount } from "@/api/queries/notifications";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Skeleton } from "@/components/ui/skeleton";
import { NotificationItem } from "./NotificationItem";
import { useNewAlertToasts } from "./useNewAlertToasts";
import { useOpenNotification } from "./useOpenNotification";

export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const headingId = useId();
  useNewAlertToasts();
  const { data: count } = useUnreadCount();
  const unread = count?.total ?? 0;
  const list = useNotifications({ unread: true, limit: 5 }, { enabled: open });
  const openNotification = useOpenNotification(() => setOpen(false));

  const [announcement, setAnnouncement] = useState("");
  const previous = useRef<number | null>(null);
  const loaded = count !== undefined;
  // Announce count changes politely, but never the initial load.
  useEffect(() => {
    if (!loaded) return;
    const prev = previous.current;
    previous.current = unread;
    if (prev === null || prev === unread) return;
    setAnnouncement(
      unread === 0
        ? "No unread alerts"
        : `${unread} unread ${unread === 1 ? "alert" : "alerts"}`,
    );
  }, [loaded, unread]);

  return (
    <>
      <span role="status" aria-live="polite" className="sr-only">
        {announcement}
      </span>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button
            variant="ghost"
            size="icon"
            className="relative"
            aria-label={unread > 0 ? `Alerts, ${unread} unread` : "Alerts"}
          >
            <Bell aria-hidden="true" />
            {unread > 0 && (
              <span
                aria-hidden="true"
                className="tabular absolute right-0.5 top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-semibold leading-none text-primary-foreground"
              >
                {unread > 99 ? "99+" : unread}
              </span>
            )}
          </Button>
        </PopoverTrigger>
        <PopoverContent align="end" className="w-80 p-2" aria-labelledby={headingId}>
          <h2 id={headingId} className="px-2 py-1 text-sm font-semibold">
            Alerts
          </h2>
          {list.isPending && open ? (
            <div className="space-y-2 p-2" data-testid="bell-loading">
              {Array.from({ length: 3 }, (_, i) => (
                <Skeleton key={i} className="h-10 w-full" />
              ))}
            </div>
          ) : list.isError ? (
            <p className="px-2 py-3 text-sm text-muted-foreground">
              Couldn&apos;t load alerts.
            </p>
          ) : !list.data || list.data.items.length === 0 ? (
            <p className="px-2 py-3 text-sm text-muted-foreground">
              You&apos;re all caught up.
            </p>
          ) : (
            <ul className="max-h-96 overflow-y-auto">
              {list.data.items.map((n) => (
                <li key={n.id}>
                  <NotificationItem notification={n} onSelect={openNotification} />
                </li>
              ))}
            </ul>
          )}
          <div className="border-t px-2 pt-2">
            <Link
              to="/notifications"
              onClick={() => setOpen(false)}
              className="text-sm font-medium hover:underline"
            >
              View all alerts
            </Link>
          </div>
        </PopoverContent>
      </Popover>
    </>
  );
}
