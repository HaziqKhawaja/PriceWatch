import type { WatchSummary } from "@/api/queries/watches";
import { Badge } from "@/components/ui/badge";

export function StatusBadges({
  watch,
  hideEmpty = false,
}: {
  watch: WatchSummary;
  hideEmpty?: boolean;
}) {
  const any = watch.price_alert_active || !watch.active || watch.notify_on_restock;
  if (!any && hideEmpty) return null;
  if (!any) return <span className="text-muted-foreground">—</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {watch.price_alert_active && <Badge className="whitespace-nowrap">At target</Badge>}
      {!watch.active && (
        <Badge variant="secondary" className="whitespace-nowrap">
          Paused
        </Badge>
      )}
      {watch.notify_on_restock && (
        <Badge variant="outline" className="whitespace-nowrap">
          Restock alerts
        </Badge>
      )}
    </div>
  );
}
