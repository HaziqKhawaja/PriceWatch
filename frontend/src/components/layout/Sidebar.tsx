import { Bell, LayoutList, LogOut, TrendingDown } from "lucide-react";
import { NavLink } from "react-router";
import { useMe } from "@/api/queries/auth";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { cn } from "@/lib/utils";
import { useLogoutAction } from "./useLogoutAction";

const NAV_ITEMS = [
  { to: "/", label: "Watchlist", icon: LayoutList, end: true },
  { to: "/notifications", label: "Alerts", icon: Bell, end: false },
];

export function Wordmark({ className }: { className?: string }) {
  return (
    <div
      className={cn("flex items-center gap-2 font-semibold tracking-tight", className)}
    >
      <span className="flex h-7 w-7 items-center justify-center rounded-md bg-primary text-primary-foreground">
        <TrendingDown className="h-4 w-4" aria-hidden="true" />
      </span>
      <span>PriceWatch</span>
    </div>
  );
}

interface SidebarProps {
  /** Called after a nav link is clicked (used to close the mobile sheet). */
  onNavigate?: () => void;
  className?: string;
}

export function Sidebar({ onNavigate, className }: SidebarProps) {
  const { data: user } = useMe();
  const logout = useLogoutAction();

  return (
    <div className={cn("flex h-full flex-col bg-background", className)}>
      <div className="flex h-14 shrink-0 items-center px-4">
        <Wordmark />
      </div>
      <nav aria-label="Main" className="flex-1 space-y-1 px-3 py-2">
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                isActive
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
              )
            }
          >
            <Icon className="h-4 w-4" aria-hidden="true" />
            {label}
          </NavLink>
        ))}
      </nav>
      <Separator />
      <div className="space-y-2 p-4">
        {user && (
          <p className="truncate text-sm text-muted-foreground" title={user.email}>
            {user.email}
          </p>
        )}
        <Button
          variant="ghost"
          size="sm"
          className="-ml-3 justify-start"
          onClick={logout}
        >
          <LogOut aria-hidden="true" />
          Log out
        </Button>
      </div>
    </div>
  );
}
