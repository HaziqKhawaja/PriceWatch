import { createContext, useContext } from "react";

export interface AddProductDialogApi {
  /** Open the global "Add product" dialog. */
  open: () => void;
}

export const AddProductDialogContext = createContext<AddProductDialogApi | null>(null);

export function useAddProductDialog(): AddProductDialogApi {
  const ctx = useContext(AddProductDialogContext);
  if (!ctx)
    throw new Error("useAddProductDialog must be used inside AddProductDialogProvider");
  return ctx;
}
