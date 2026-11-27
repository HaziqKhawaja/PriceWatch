import { lazy, Suspense, useMemo, useState, type ReactNode } from "react";
import { AddProductDialogContext } from "./add-product-context";

// The dialog's form stack (react-hook-form + zod) is only needed once the user
// asks to add a product, so it loads on first open instead of with the shell.
const AddProductDialog = lazy(() =>
  import("./AddProductDialog").then((m) => ({ default: m.AddProductDialog })),
);

export function AddProductDialogProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  // Stays mounted after the first open so the close animation and form reset work.
  const [requested, setRequested] = useState(false);
  const api = useMemo(
    () => ({
      open: () => {
        setRequested(true);
        setOpen(true);
      },
    }),
    [],
  );
  return (
    <AddProductDialogContext.Provider value={api}>
      {children}
      {requested && (
        <Suspense fallback={null}>
          <AddProductDialog open={open} onOpenChange={setOpen} />
        </Suspense>
      )}
    </AddProductDialogContext.Provider>
  );
}
