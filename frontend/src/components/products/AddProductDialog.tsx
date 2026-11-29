import { useCallback, useEffect, useRef, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { z } from "@/lib/zod";
import { useAddProduct } from "@/api/queries/products";
import type { VariantChoices } from "@/api/errors";
import { VariantPicker } from "@/components/variants/VariantPicker";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";
import { BrowseWebsiteTab } from "./discovery/BrowseWebsiteTab";

export const INVALID_URL_MESSAGE =
  "Enter a full product URL starting with http:// or https://";
export const UNKNOWN_STOCK_NOTE =
  "Price tracked. This store doesn't publish stock data, so restock alerts aren't available.";
export const SCRAPE_FAILED_MESSAGE = "Couldn't fetch that product right now.";

type TabValue = "product" | "browse";
const TAB_STORAGE_KEY = "add-product-tab";

function readStoredTab(): TabValue {
  try {
    return sessionStorage.getItem(TAB_STORAGE_KEY) === "browse" ? "browse" : "product";
  } catch {
    return "product";
  }
}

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
  const [tab, setTab] = useState<TabValue>(readStoredTab);
  const [wide, setWide] = useState(false);
  const [emptyBrowse, setEmptyBrowse] = useState(false);
  // Set when POST /products asked for a variant (SPEC 20.9); swaps the form for the picker.
  const [choices, setChoices] = useState<VariantChoices | null>(null);
  // True while the Browse tab's suggestions list is open: Escape then closes only the list.
  const suggestOpen = useRef(false);
  const closeDialog = useCallback(() => onOpenChange(false), [onOpenChange]);
  const changeTab = (next: string) => {
    const value: TabValue = next === "browse" ? "browse" : "product";
    setTab(value);
    setChoices(null);
    addProduct.reset();
    try {
      sessionStorage.setItem(TAB_STORAGE_KEY, value);
    } catch {
      /* storage unavailable: the tab just isn't remembered */
    }
  };
  const showWide = tab === "browse" && wide;
  const { reset: resetMutation } = addProduct;

  // Fresh state every time the dialog is (re)opened.
  useEffect(() => {
    if (open) {
      reset({ url: "" });
      resetMutation();
      setChoices(null);
    }
  }, [open, reset, resetMutation]);

  const handleOpenChange = (next: boolean) => {
    if (!next && pending) return; // can't close while fetching
    onOpenChange(next);
  };

  const submitUrl = async (url: string) => {
    let result;
    try {
      result = await addProduct.mutateAsync(url);
    } catch (e) {
      const err = e as { status?: number; code?: string; variants?: VariantChoices };
      if (err.status === 422) {
        setError("url", { message: INVALID_URL_MESSAGE }, { shouldFocus: true });
      } else if (err.code === "variant_required" && err.variants) {
        addProduct.reset();
        setChoices(err.variants);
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
    setChoices(null);
    navigate(`/products/${product.id}`);
  };
  const onSubmit = ({ url }: FormValues) => submitUrl(url);
  const backToForm = () => {
    setChoices(null);
    addProduct.reset();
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
        className={cn(showWide && "flex h-[85vh] max-w-5xl flex-col")}
        onEscapeKeyDown={(e) => (pending || suggestOpen.current) && e.preventDefault()}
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
        <Tabs
          value={tab}
          onValueChange={changeTab}
          className={cn(showWide && "flex min-h-0 flex-1 flex-col")}
        >
          <TabsList className="grid w-full grid-cols-2">
            <TabsTrigger
              value="product"
              data-highlight={emptyBrowse || undefined}
              className="data-[highlight]:ring-2 data-[highlight]:ring-primary"
            >
              Product URL
            </TabsTrigger>
            <TabsTrigger value="browse">Browse a website</TabsTrigger>
          </TabsList>
          <TabsContent
            value="product"
            className="mt-4"
            aria-labelledby={undefined}
            aria-label="Add a single product"
          >
            {choices ? (
              <div className="space-y-4">
                <div className="space-y-2">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={pending}
                    onClick={backToForm}
                  >
                    ← Back
                  </Button>
                  <p className="text-sm">
                    {choices.title} has several variants. Pick one to track.
                  </p>
                </div>
                <VariantPicker
                  options={choices.options}
                  variants={choices.variants}
                  currency={choices.currency}
                  currentVariantId={null}
                  confirmLabel="Add this variant"
                  pending={pending}
                  error={showAlert ? alertMessage : null}
                  onConfirm={(variant) => void submitUrl(variant.url)}
                />
              </div>
            ) : (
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
                    <p
                      id="product-url-error"
                      role="alert"
                      className="text-sm text-destructive"
                    >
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
            )}
          </TabsContent>
          <TabsContent
            value="browse"
            forceMount
            aria-labelledby={undefined}
            aria-label="Browse a website"
            className={cn(
              "mt-4 data-[state=inactive]:hidden",
              showWide && "flex min-h-0 flex-1 flex-col",
            )}
          >
            <BrowseWebsiteTab
              onClose={closeDialog}
              onWideChange={setWide}
              onEmptyChange={setEmptyBrowse}
              onUseProductTab={() => changeTab("product")}
              escapeGuard={suggestOpen}
            />
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}
