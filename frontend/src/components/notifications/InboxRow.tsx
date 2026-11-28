import { Link } from "react-router";
import { Check, Mail, TriangleAlert } from "lucide-react";
import type { Notification } from "@/api/queries/notifications";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatDateTime, formatRelativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { NotificationMessage } from "./NotificationMessage";
import { notificationPresentation } from "./notificationType";

export function InboxRow({
  notification: n,
  onMarkRead,
}: {
  notification: Notification;
  onMarkRead: (id: number) => void;
}) {
  const { Icon, label, className } = notificationPresentation(n.type);
  const unread = n.read_at === null;
  return (
    <li
      className={cn(
        "flex items-start gap-3 rounded-lg border bg-card p-3 text-card-foreground",
        !unread && "opacity-70",
      )}
    >
      <Icon aria-hidden="true" className={cn("mt-0.5 h-5 w-5 shrink-0", className)} />
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {unread && (
            <span
              className="h-2 w-2 rounded-full bg-primary"
              data-testid="unread-dot"
              aria-hidden="true"
            />
          )}
          {unread && <span className="sr-only">Unread</span>}
          <span className="font-medium">{label}</span>
          <Tooltip>
            <TooltipTrigger asChild>
              <span tabIndex={0}>{formatRelativeTime(n.created_at)}</span>
            </TooltipTrigger>
            <TooltipContent>{formatDateTime(n.created_at)}</TooltipContent>
          </Tooltip>
        </div>
        <p className="text-sm">
          <NotificationMessage
            message={n.message}
            price={n.price}
            currency={n.currency}
          />
        </p>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <Link
            to={`/products/${n.product_id}`}
            className="truncate text-muted-foreground hover:underline"
          >
            {n.product_title}
          </Link>
          {n.delivery_error ? (
            <Tooltip>
              <TooltipTrigger asChild>
                <span
                  tabIndex={0}
                  className="inline-flex items-center gap-1 text-xs text-price-up"
                >
                  <TriangleAlert aria-hidden="true" className="h-3.5 w-3.5" />
                  Webhook failed
                </span>
              </TooltipTrigger>
              <TooltipContent>{n.delivery_error}</TooltipContent>
            </Tooltip>
          ) : n.delivered ? (
            <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
              <Check aria-hidden="true" className="h-3.5 w-3.5" />
              Delivered
            </span>
          ) : null}
          <EmailStatus status={n.email_status} error={n.email_error} />
        </div>
      </div>
      {unread && (
        <Button variant="ghost" size="sm" onClick={() => onMarkRead(n.id)}>
          Mark read
        </Button>
      )}
    </li>
  );
}

function EmailStatus({
  status,
  error,
}: {
  status: Notification["email_status"];
  error: Notification["email_error"];
}) {
  if (status === "sent") {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
        <Mail aria-hidden="true" className="h-3.5 w-3.5" />
        Emailed
      </span>
    );
  }
  if (status !== "failed" && status !== "skipped") return null;
  const failed = status === "failed";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          className={cn(
            "inline-flex items-center gap-1 text-xs",
            failed ? "text-price-up" : "text-muted-foreground",
          )}
        >
          <Mail aria-hidden="true" className="h-3.5 w-3.5" />
          {failed ? "Email failed" : "Email skipped"}
        </span>
      </TooltipTrigger>
      {error && <TooltipContent>{error}</TooltipContent>}
    </Tooltip>
  );
}
