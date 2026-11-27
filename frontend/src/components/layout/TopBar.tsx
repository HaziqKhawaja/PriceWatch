import { Menu, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useAddProductDialog } from "@/components/products/add-product-context";
import { NotificationBell } from "@/components/notifications/NotificationBell";
import { ThemeToggle } from "./ThemeToggle";
import { UserMenu } from "./UserMenu";

export function TopBar({ onOpenNav }: { onOpenNav: () => void }) {
  const addProduct = useAddProductDialog();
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
        <Button size="sm" aria-label="Add product" onClick={addProduct.open}>
          <Plus aria-hidden="true" />
          <span className="hidden sm:inline">Add product</span>
        </Button>
      </div>
      <div className="flex items-center gap-1">
        <NotificationBell />
        <ThemeToggle />
        <UserMenu />
      </div>
    </header>
  );
}
