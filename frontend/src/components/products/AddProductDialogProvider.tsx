import { useMemo, useState, type ReactNode } from "react";
import { AddProductDialog } from "./AddProductDialog";
import { AddProductDialogContext } from "./add-product-context";

export function AddProductDialogProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const api = useMemo(() => ({ open: () => setOpen(true) }), []);
  return (
    <AddProductDialogContext.Provider value={api}>
      {children}
      <AddProductDialog open={open} onOpenChange={setOpen} />
    </AddProductDialogContext.Provider>
  );
}
