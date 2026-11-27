import { useEffect } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { z } from "@/lib/zod";
import { useAddProduct } from "@/api/queries/products";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export const INVALID_URL_MESSAGE =
  "Enter a full product URL starting with http:// or https://";
export const UNKNOWN_STOCK_NOTE =
  "Price tracked. This store doesn't publish stock data, so restock alerts aren't available.";
export const SCRAPE_FAILED_MESSAGE = "Couldn't fetch that product right now.";

function isHttpUrl(value: string): boolean {
  try {
    const { protocol } = new URL(value);
    return protocol === "http:" || protocol === "https:";
  } catch {
    return false;
  }
}

const schema = z.object({
  url: z
    .string()
    .trim()
    .min(1, "Enter a product URL")
    .refine(isHttpUrl, INVALID_URL_MESSAGE),
});
type FormValues = z.infer<typeof schema>;

interface AddProductDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function AddProductDialog({ open, onOpenChange }: AddProductDialogProps) {
  const navigate = useNavigate();
  const addProduct = useAddProduct();
  const {
    register,
    handleSubmit,
    setError,
    reset,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { url: "" },
  });
  const pending = addProduct.isPending;
  const { reset: resetMutation } = addProduct;

  // Fresh state every time the dialog is (re)opened.
  useEffect(() => {
    if (open) {
      reset({ url: "" });
      resetMutation();
    }
  }, [open, reset, resetMutation]);

  const handleOpenChange = (next: boolean) => {
    if (!next && pending) return; // can't close while fetching
    onOpenChange(next);
  };

  const onSubmit = async ({ url }: FormValues) => {
    let result;
    try {
      result = await addProduct.mutateAsync(url);
    } catch (e) {
      const status = (e as { status?: number }).status;
      if (status === 422) {
        setError("url", { message: INVALID_URL_MESSAGE }, { shouldFocus: true });
      }
      return; // other errors are rendered from the mutation state
    }
    const { product, created } = result;
    const message = created
      ? `Now watching ${product.title}`
      : `Added ${product.title} to your watchlist`;
    if (product.in_stock === null) {
      toast.success(message, { description: UNKNOWN_STOCK_NOTE });
    } else {
      toast.success(message);
    }
    onOpenChange(false);
    reset({ url: "" });
    navigate(`/products/${product.id}`);
  };

  const error = addProduct.error;
  const status = error?.status;
  const showAlert = error != null && status !== 422;
  // Coded errors (spec 16.7) carry a user-facing message; only uncoded 502s get the generic one.
  const alertMessage =
    status === 502 && !error?.code ? SCRAPE_FAILED_MESSAGE : error?.message;
  const urlError = errors.url?.message;

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent
        onEscapeKeyDown={(e) => pending && e.preventDefault()}
        onPointerDownOutside={(e) => pending && e.preventDefault()}
        onInteractOutside={(e) => pending && e.preventDefault()}
      >
        <DialogHeader>
          <DialogTitle>Add a product</DialogTitle>
          <DialogDescription>
            Paste a product page URL from a supported store. We&apos;ll fetch its current
            price and start watching it.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4">
          {showAlert && (
            <Alert variant="destructive">
              <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
                <span>{alertMessage}</span>
                {status === 502 && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={pending}
                    onClick={() => void handleSubmit(onSubmit)()}
                  >
                    Try again
                  </Button>
                )}
              </AlertDescription>
            </Alert>
          )}
          <div className="space-y-2">
            <Label htmlFor="product-url">Product URL</Label>
            <Input
              id="product-url"
              type="url"
              autoFocus
              autoComplete="off"
              placeholder="https://shopalpha.mock/items/1001"
              disabled={pending}
              aria-invalid={urlError ? true : undefined}
              aria-describedby={urlError ? "product-url-error" : undefined}
              {...register("url")}
            />
            {urlError && (
              <p id="product-url-error" role="alert" className="text-sm text-destructive">
                {urlError}
              </p>
            )}
          </div>
          <DialogFooter>
            <Button type="submit" disabled={pending}>
              {pending && <Loader2 className="animate-spin" aria-hidden="true" />}
              {pending ? "Fetching product…" : "Add product"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
