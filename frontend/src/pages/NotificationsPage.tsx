import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router";
import {
  INBOX_PAGE_SIZE,
  useMarkRead,
  useNotifications,
  useUnreadCount,
} from "@/api/queries/notifications";
import { InboxRow } from "@/components/notifications/InboxRow";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

const EMPTY_ALL =
  "No alerts yet — we'll let you know when a price drops below your target or an item comes back in stock.";

export function NotificationsPage() {
  useDocumentTitle("Alerts");
  const [params, setParams] = useSearchParams();
  const unreadCount = useUnreadCount({ poll: false });
  const tabParam = params.get("tab");
  // Default tab is decided once the count first resolves, so marking the last
  // alert read doesn't flip the tab underneath the user.
  const defaultTab = useRef<"unread" | "all" | null>(null);
  if (defaultTab.current === null && unreadCount.data) {
    defaultTab.current = unreadCount.data.total === 0 ? "all" : "unread";
  }
  const tab =
    tabParam === "all" || tabParam === "unread"
      ? tabParam
      : (defaultTab.current ?? "unread");
  const page = Math.max(1, Number.parseInt(params.get("page") ?? "1", 10) || 1);
  const offset = (page - 1) * INBOX_PAGE_SIZE;
  const { data, isPending, isError, error, refetch, isFetching } = useNotifications({
    unread: tab === "unread",
    limit: INBOX_PAGE_SIZE,
    offset,
  });
  const markRead = useMarkRead();

  const setTab = (next: string) =>
    setParams((prev) => {
      const p = new URLSearchParams(prev);
      p.set("tab", next);
      p.delete("page");
      return p;
    });
  const goToPage = (n: number) =>
    setParams((prev) => {
      const p = new URLSearchParams(prev);
      if (n <= 1) p.delete("page");
      else p.set("page", String(n));
      return p;
    });

  const total = data?.total ?? 0;
  const loadedTotal = data?.total;

  // Marking alerts read on the Unread tab can leave the current page past the end.
  useEffect(() => {
    if (loadedTotal === undefined || page <= 1 || offset < loadedTotal) return;
    const lastPage = Math.max(1, Math.ceil(loadedTotal / INBOX_PAGE_SIZE));
    setParams(
      (prev) => {
        const p = new URLSearchParams(prev);
        if (lastPage <= 1) p.delete("page");
        else p.set("page", String(lastPage));
        return p;
      },
      { replace: true },
    );
  }, [loadedTotal, page, offset, setParams]);

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold tracking-tight">Alerts</h1>
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="unread">Unread</TabsTrigger>
          <TabsTrigger value="all">All</TabsTrigger>
        </TabsList>
        <TabsContent value={tab} className="mt-4 space-y-4">
          {isPending ? (
            <div className="space-y-2" data-testid="inbox-loading" aria-busy="true">
              {Array.from({ length: 4 }, (_, i) => (
                <Skeleton key={i} className="h-20 w-full" />
              ))}
            </div>
          ) : isError ? (
            <Card role="alert">
              <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div>
                  <p className="font-medium">Couldn&apos;t load alerts</p>
                  <p className="text-sm text-muted-foreground">{error.message}</p>
                </div>
                <Button
                  variant="outline"
                  onClick={() => void refetch()}
                  disabled={isFetching}
                >
                  Retry
                </Button>
              </CardContent>
            </Card>
          ) : data.items.length === 0 ? (
            <Card>
              <CardContent className="p-6 text-sm text-muted-foreground">
                {tab === "unread" ? "No unread alerts" : EMPTY_ALL}
              </CardContent>
            </Card>
          ) : (
            <>
              <ul className="space-y-2" aria-label="Alerts">
                {data.items.map((n) => (
                  <InboxRow key={n.id} notification={n} onMarkRead={markRead.mutate} />
                ))}
              </ul>
              {total > INBOX_PAGE_SIZE && (
                <nav
                  aria-label="Pagination"
                  className="flex items-center justify-between gap-2 text-sm"
                >
                  <span className="tabular text-muted-foreground">
                    Showing {offset + 1}–{Math.min(offset + INBOX_PAGE_SIZE, total)} of{" "}
                    {total}
                  </span>
                  <div className="flex gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={page <= 1}
                      onClick={() => goToPage(page - 1)}
                    >
                      Previous
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={offset + INBOX_PAGE_SIZE >= total}
                      onClick={() => goToPage(page + 1)}
                    >
                      Next
                    </Button>
                  </div>
                </nav>
              )}
            </>
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}
