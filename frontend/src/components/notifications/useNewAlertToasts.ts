import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { notificationKeys, useUnreadCount } from "@/api/queries/notifications";

/** Toasts when the polled unread total increases (never on the first load). */
export function useNewAlertToasts() {
  const queryClient = useQueryClient();
  const { data } = useUnreadCount();
  const total = data?.total;
  const newest = data?.items[0]?.message;
  const previous = useRef<number | null>(null);

  useEffect(() => {
    if (total === undefined) return;
    const prev = previous.current;
    previous.current = total;
    if (prev === null || total <= prev) return;
    const added = total - prev;
    if (added === 1 && newest) toast(`New alert: ${newest}`);
    else toast(`${added} new alerts`);
    void queryClient.invalidateQueries({ queryKey: notificationKeys.lists });
    void queryClient.invalidateQueries({ queryKey: ["watches", "summary"] });
  }, [total, newest, queryClient]);
}
