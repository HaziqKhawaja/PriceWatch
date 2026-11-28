import { useEffect, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { useMe, useSendVerificationEmail } from "@/api/queries/auth";
import {
  useCreateWatch,
  useDeleteWatch,
  useUpdateWatch,
  type Watch,
} from "@/api/queries/watches";
import type { ApiRequestError } from "@/api/request";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Switch } from "@/components/ui/switch";
import { currencyPrefix, type Currency } from "@/lib/format";
import {
  buildCreateBody,
  buildPatch,
  defaultValues,
  isDirty,
  watchFormSchema,
  type WatchFormValues,
} from "./watchForm";

export type EditWatchSheetProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  productTitle: string;
  /** edit mode when a watch is given; create mode (POST) when null */
  watch: Watch | null;
  productId: number;
  /** currency of the product; sets the target price input prefix */
  currency?: Currency;
  /** true when the product was scraped but the store publishes no stock data: restock alerts are unavailable */
  stockUnknown?: boolean;
  /** called after a successful delete (product page navigates to "/") */
  onDeleted?: () => void;
};

export function EditWatchSheet({
  open,
  onOpenChange,
  productTitle,
  watch,
  productId,
  currency = "USD",
  stockUnknown = false,
  onDeleted,
}: EditWatchSheetProps) {
  const isEdit = watch !== null;
  const [discardOpen, setDiscardOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const update = useUpdateWatch();
  const create = useCreateWatch();
  const del = useDeleteWatch();
  const { data: me } = useMe();
  const sendVerification = useSendVerificationEmail();
  const emailAvailable = me?.email_alerts_available === true;
  const emailVerified = me?.email_verified === true;

  const {
    register,
    control,
    handleSubmit,
    setError,
    reset,
    watch: watchValues,
    formState: { errors },
  } = useForm<WatchFormValues>({
    resolver: zodResolver(watchFormSchema),
    defaultValues: defaultValues(watch),
  });

  // Reset to the watch's values each time the sheet opens.
  useEffect(() => {
    if (open) {
      reset(defaultValues(watch));
      setFormError(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, reset]);

  const values = watchValues();
  const dirty = isDirty(values, watch);
  const pending = update.isPending || create.isPending;
  const patch = watch ? buildPatch(values, watch) : null;
  const canSave = !pending && (isEdit ? Object.keys(patch ?? {}).length > 0 : true);

  const requestClose = (next: boolean) => {
    if (next) return onOpenChange(true);
    if (dirty) setDiscardOpen(true);
    else onOpenChange(false);
  };

  const handleError = (error: ApiRequestError) => {
    let mapped = false;
    if (error.status === 422) {
      for (const field of ["target_price", "webhook_url"] as const) {
        const message = error.fieldErrors[field];
        if (message) {
          setError(field, { message });
          mapped = true;
        }
      }
    }
    if (!mapped) setFormError(error.message);
  };

  const onSubmit = (data: WatchFormValues) => {
    setFormError(null);
    if (watch) {
      update.mutate(
        { id: watch.id, patch: buildPatch(data, watch) },
        {
          onSuccess: () => {
            toast.success("Watch updated");
            onOpenChange(false);
          },
          onError: handleError,
        },
      );
    } else {
      create.mutate(buildCreateBody(data, productId), {
        onSuccess: () => {
          toast.success("Now watching this product");
          onOpenChange(false);
        },
        onError: (error) => {
          if (error.status === 409) {
            toast.error("You're already watching this product");
            onOpenChange(false);
          } else handleError(error);
        },
      });
    }
  };

  const sendVerificationEmail = () => {
    sendVerification.mutate(undefined, {
      onSuccess: () => toast.success(`Verification email sent to ${me?.email ?? ""}`),
      onError: (error) => toast.error(error.message),
    });
  };

  const confirmDelete = () => {
    if (!watch) return;
    del.mutate(watch.id, {
      onSuccess: () => {
        toast.success(`Stopped watching ${productTitle}`);
        setDeleteOpen(false);
        onOpenChange(false);
        onDeleted?.();
      },
      onError: (e) => {
        toast.error(e.message);
        setDeleteOpen(false);
      },
    });
  };

  const priceError = errors.target_price?.message;
  const webhookError = errors.webhook_url?.message;

  return (
    <>
      <Sheet open={open} onOpenChange={requestClose}>
        <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-md">
          <SheetHeader>
            <SheetTitle>{isEdit ? "Edit watch" : "Watch this product"}</SheetTitle>
            <SheetDescription>{productTitle}</SheetDescription>
          </SheetHeader>
          <form onSubmit={handleSubmit(onSubmit)} noValidate className="mt-6 space-y-6">
            {formError && (
              <Alert variant="destructive">
                <AlertDescription>{formError}</AlertDescription>
              </Alert>
            )}
            <div className="space-y-2">
              <Label htmlFor="watch-target-price">Target price</Label>
              <div className="relative">
                <span
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                >
                  {currencyPrefix(currency)}
                </span>
                <Input
                  id="watch-target-price"
                  inputMode="decimal"
                  autoComplete="off"
                  placeholder="34.99"
                  className={currency === "CAD" ? "pl-11" : "pl-7"}
                  aria-invalid={priceError ? true : undefined}
                  aria-describedby={
                    priceError
                      ? "watch-target-price-help watch-target-price-error"
                      : "watch-target-price-help"
                  }
                  {...register("target_price")}
                />
              </div>
              <p id="watch-target-price-help" className="text-sm text-muted-foreground">
                We&apos;ll alert you when the price drops to or below this.
              </p>
              {priceError && (
                <p
                  id="watch-target-price-error"
                  role="alert"
                  className="text-sm text-destructive"
                >
                  {priceError}
                </p>
              )}
            </div>

            <div className="flex items-start justify-between gap-4">
              <div className="space-y-1">
                <Label htmlFor="watch-restock">Restock alerts</Label>
                <p id="watch-restock-help" className="text-sm text-muted-foreground">
                  {stockUnknown
                    ? "Unavailable: this store doesn't publish stock data."
                    : "Alert me when it comes back in stock"}
                </p>
              </div>
              <Controller
                control={control}
                name="notify_on_restock"
                render={({ field }) => (
                  <Switch
                    id="watch-restock"
                    aria-describedby="watch-restock-help"
                    checked={field.value}
                    disabled={stockUnknown}
                    onCheckedChange={field.onChange}
                  />
                )}
              />
            </div>

            <div className="flex items-start justify-between gap-4">
              <div className="space-y-1">
                <Label htmlFor="watch-email">Email alerts</Label>
                <p id="watch-email-help" className="text-sm text-muted-foreground">
                  {!emailAvailable
                    ? "Email isn't set up on this server."
                    : emailVerified
                      ? `Email me at ${me?.email}.`
                      : "Verify your email to receive these."}
                </p>
                {emailAvailable && !emailVerified && (
                  <Button
                    type="button"
                    variant="link"
                    className="h-auto p-0"
                    disabled={sendVerification.isPending}
                    onClick={sendVerificationEmail}
                  >
                    Send verification email
                  </Button>
                )}
              </div>
              <Controller
                control={control}
                name="notify_by_email"
                render={({ field }) => (
                  <Switch
                    id="watch-email"
                    aria-describedby="watch-email-help"
                    checked={field.value}
                    // Still allow switching off if email was disabled server-side later.
                    disabled={!emailAvailable && !field.value}
                    onCheckedChange={field.onChange}
                  />
                )}
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="watch-webhook">Webhook URL</Label>
              <Input
                id="watch-webhook"
                type="url"
                autoComplete="off"
                placeholder="https://example.com/hook"
                aria-invalid={webhookError ? true : undefined}
                aria-describedby={
                  webhookError
                    ? "watch-webhook-help watch-webhook-error"
                    : "watch-webhook-help"
                }
                {...register("webhook_url")}
              />
              <p id="watch-webhook-help" className="text-sm text-muted-foreground">
                We&apos;ll POST alerts to this URL
              </p>
              {webhookError && (
                <p
                  id="watch-webhook-error"
                  role="alert"
                  className="text-sm text-destructive"
                >
                  {webhookError}
                </p>
              )}
            </div>

            {isEdit && (
              <div className="flex items-center justify-between gap-4">
                <Label htmlFor="watch-active">Active</Label>
                <Controller
                  control={control}
                  name="active"
                  render={({ field }) => (
                    <div className="flex items-center gap-2">
                      <span
                        className="text-sm text-muted-foreground"
                        data-testid="watch-active-state"
                      >
                        {field.value ? "Active" : "Paused"}
                      </span>
                      <Switch
                        id="watch-active"
                        checked={field.value}
                        onCheckedChange={field.onChange}
                      />
                    </div>
                  )}
                />
              </div>
            )}

            <SheetFooter className="gap-2 sm:space-x-0">
              <Button type="button" variant="outline" onClick={() => requestClose(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={!canSave}>
                {pending && <Loader2 className="animate-spin" aria-hidden="true" />}
                {isEdit ? "Save changes" : "Start watching"}
              </Button>
            </SheetFooter>

            {isEdit && (
              <div className="border-t pt-6">
                <Button
                  type="button"
                  variant="outline"
                  className="w-full border-destructive/50 text-destructive hover:bg-destructive/10 hover:text-destructive"
                  onClick={() => setDeleteOpen(true)}
                >
                  Stop watching
                </Button>
              </div>
            )}
          </form>
        </SheetContent>
      </Sheet>

      <AlertDialog open={discardOpen} onOpenChange={setDiscardOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Discard changes?</AlertDialogTitle>
            <AlertDialogDescription>
              Your edits to this watch haven&apos;t been saved.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep editing</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                setDiscardOpen(false);
                onOpenChange(false);
              }}
            >
              Discard
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Stop watching {productTitle}?</AlertDialogTitle>
            <AlertDialogDescription>
              Your alert history for this product will be removed.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              disabled={del.isPending}
              onClick={(e) => {
                e.preventDefault();
                confirmDelete();
              }}
            >
              Stop watching
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
