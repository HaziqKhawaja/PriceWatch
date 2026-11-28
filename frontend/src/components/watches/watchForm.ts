import { z } from "@/lib/zod";
import type { Watch, WatchCreate, WatchUpdate } from "@/api/queries/watches";

export const INVALID_PRICE_MESSAGE = "Enter a price like 34.99";
export const INVALID_WEBHOOK_MESSAGE =
  "Enter a full URL starting with http:// or https://";

function isHttpUrl(value: string): boolean {
  try {
    const { protocol } = new URL(value);
    return protocol === "http:" || protocol === "https:";
  } catch {
    return false;
  }
}

export const watchFormSchema = z.object({
  target_price: z
    .string()
    .trim()
    .refine(
      (v) => v === "" || (/^\d+(\.\d{1,2})?$/.test(v) && Number(v) > 0),
      INVALID_PRICE_MESSAGE,
    ),
  notify_on_restock: z.boolean(),
  notify_by_email: z.boolean(),
  webhook_url: z
    .string()
    .trim()
    .refine((v) => v === "" || isHttpUrl(v), INVALID_WEBHOOK_MESSAGE),
  active: z.boolean(),
});

export type WatchFormValues = z.infer<typeof watchFormSchema>;

export function defaultValues(watch: Watch | null): WatchFormValues {
  return {
    target_price: watch?.target_price ?? "",
    notify_on_restock: watch?.notify_on_restock ?? false,
    notify_by_email: watch?.notify_by_email ?? false,
    webhook_url: watch?.webhook_url ?? "",
    active: watch?.active ?? true,
  };
}

const normPrice = (v: string | null | undefined): string => {
  const t = (v ?? "").trim();
  return t === "" ? "" : Number(t).toFixed(2);
};

/** Only the fields that differ from `watch`; cleared price/webhook become explicit null. */
export function buildPatch(values: WatchFormValues, watch: Watch): WatchUpdate {
  const patch: WatchUpdate = {};
  const price = normPrice(values.target_price);
  if (price !== normPrice(watch.target_price)) {
    patch.target_price = price === "" ? null : price;
  }
  if (values.notify_on_restock !== watch.notify_on_restock) {
    patch.notify_on_restock = values.notify_on_restock;
  }
  if (values.notify_by_email !== watch.notify_by_email) {
    patch.notify_by_email = values.notify_by_email;
  }
  const webhook = values.webhook_url.trim();
  if (webhook !== (watch.webhook_url ?? "")) {
    patch.webhook_url = webhook === "" ? null : webhook;
  }
  if (values.active !== watch.active) patch.active = values.active;
  return patch;
}

/** POST body; empty optional fields are omitted. */
export function buildCreateBody(values: WatchFormValues, productId: number): WatchCreate {
  const body: WatchCreate = {
    product_id: productId,
    notify_on_restock: values.notify_on_restock,
    notify_by_email: values.notify_by_email,
  };
  const price = normPrice(values.target_price);
  if (price !== "") body.target_price = price;
  const webhook = values.webhook_url.trim();
  if (webhook !== "") body.webhook_url = webhook;
  return body;
}

/** True when the form differs from its initial state. */
export function isDirty(values: WatchFormValues, watch: Watch | null): boolean {
  const base = defaultValues(watch);
  return (
    normPrice(values.target_price) !== normPrice(base.target_price) ||
    values.notify_on_restock !== base.notify_on_restock ||
    values.notify_by_email !== base.notify_by_email ||
    values.webhook_url.trim() !== base.webhook_url ||
    (watch !== null && values.active !== base.active)
  );
}
