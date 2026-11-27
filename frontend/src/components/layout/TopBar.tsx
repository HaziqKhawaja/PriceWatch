import { Menu } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "./ThemeToggle";
import { UserMenu } from "./UserMenu";

export function TopBar({ onOpenNav }: { onOpenNav: () => void }) {
  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-4 backdrop-blur md:px-6">
      <Button
        variant="ghost"
        size="icon"
        className="md:hidden"
        aria-label="Open navigation"
        onClick={onOpenNav}
      >
        <Menu aria-hidden="true" />
      </Button>
      <div className="flex flex-1 items-center gap-2">
        {/* F3: "Add product" button goes here (left side of the top bar). */}
      </div>
      <div className="flex items-center gap-1">
        {/* F5: notification bell with unread badge goes here, before the theme toggle. */}
        <ThemeToggle />
        <UserMenu />
      </div>
    </header>
  );
}
