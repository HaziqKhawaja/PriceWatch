import { Bell, PackageCheck, TrendingDown, type LucideIcon } from "lucide-react";

export interface NotificationPresentation {
  label: string;
  Icon: LucideIcon;
  className: string;
}

export function notificationPresentation(type: string): NotificationPresentation {
  switch (type) {
    case "price_drop":
      return { label: "Price drop", Icon: TrendingDown, className: "text-price-down" };
    case "restock":
      return { label: "Back in stock", Icon: PackageCheck, className: "text-primary" };
    default:
      return { label: "Alert", Icon: Bell, className: "text-muted-foreground" };
  }
}
