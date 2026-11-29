import { useEffect, useRef, useState, type MutableRefObject } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "@/lib/zod";
import {
  useDiscover,
  type DiscoveryRead,
  type SiteSuggestion,
} from "@/api/queries/discovery";
import type { ApiRequestError } from "@/api/request";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { TooltipProvider } from "@/components/ui/tooltip";
import { DiscoveryGrid } from "./DiscoveryGrid";
import { SiteSuggestInput } from "./SiteSuggestInput";
import {
  INVALID_STORE_URL_MESSAGE,
  normalizeStoreUrl,
  rateLimitMessage,
} from "./discoveryState";

export const EMPTY_RESULT_MESSAGE =
  "We couldn't find products on that page. Try a category page, or add a product URL directly.";
export const PAGE_FAILED_MESSAGE = "Couldn't load that page right now.";

const schema = z.object({
  url: z
    .string()
    .trim()
    .refine((v) => normalizeStoreUrl(v) !== null, INVALID_STORE_URL_MESSAGE),
});
type FormValues = z.infer<typeof schema>;

interface Props {
  onClose: () => void;
  /** True while the skeleton or grid is showing (the dialog widens). */
  onWideChange: (wide: boolean) => void;
  /** True while the empty-result message is showing (highlights the Product URL tab). */
  onEmptyChange: (empty: boolean) => void;
  onUseProductTab: () => void;
  /** Set while the suggestions list is open (the dialog then leaves Escape to it). */
  escapeGuard?: MutableRefObject<boolean>;
}

type Phase = "input" | "loading" | "grid";

export function BrowseWebsiteTab({
  onClose,
  onWideChange,
  onEmptyChange,
  onUseProductTab,
  escapeGuard,
}: Props) {
  const discover = useDiscover();
  const [phase, setPhase] = useState<Phase>("input");
  const [discovery, setDiscovery] = useState<DiscoveryRead | null>(null);
  const [error, setError] = useState<ApiRequestError | null>(null);
  const [empty, setEmpty] = useState(false);
  const lastUrl = useRef("");
  const requestId = useRef(0);
  const {
    register,
    handleSubmit,
    setError: setFieldError,
    setValue,
    watch,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { url: "" } });

  // A response that arrives after the dialog closed or the user went back is ignored.
  useEffect(
    () => () => {
      requestId.current += 1;
    },
    [],
  );
  useEffect(() => {
    onWideChange(phase !== "input");
    return () => onWideChange(false);
  }, [phase, onWideChange]);
  useEffect(() => {
    onEmptyChange(empty);
    return () => onEmptyChange(false);
  }, [empty, onEmptyChange]);

  const run = async (url: string) => {
    const id = ++requestId.current;
    lastUrl.current = url;
    setError(null);
    setEmpty(false);
    setPhase("loading");
    let result: DiscoveryRead;
    try {
      result = await discover.mutateAsync(url);
    } catch (e) {
      if (id !== requestId.current) return;
      const err = e as ApiRequestError;
      setPhase("input");
      if (err.status === 422) {
        setFieldError(
          "url",
          { message: INVALID_STORE_URL_MESSAGE },
          { shouldFocus: true },
        );
      } else {
        setError(err);
      }
      return;
    }
    if (id !== requestId.current) return;
    if (result.items.length === 0) {
      setEmpty(true);
      setPhase("input");
      return;
    }
    setDiscovery(result);
    setPhase("grid");
  };

  const onSubmit = ({ url }: FormValues) => {
    const normalized = normalizeStoreUrl(url);
    if (normalized) void run(normalized);
  };

  const pickSuggestion = (suggestion: SiteSuggestion) => {
    setValue("url", suggestion.url, { shouldValidate: true });
    onSubmit({ url: suggestion.url });
  };

  const back = () => {
    requestId.current += 1;
    setPhase("input");
    setError(null);
  };

  const pending = phase === "loading";
  const urlError = errors.url?.message;
  const status = error?.status;
  const alertMessage =
    status === 429 && error?.retryAfter
      ? rateLimitMessage(error.retryAfter)
      : status === 502 && !error?.code
        ? PAGE_FAILED_MESSAGE
        : error?.message;

  if (phase === "grid" && discovery) {
    return (
      <TooltipProvider delayDuration={300}>
        <DiscoveryGrid
          discovery={discovery}
          onBack={back}
          onClose={onClose}
          onBrowseAgain={() => void run(lastUrl.current)}
        />
      </TooltipProvider>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4">
      <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4">
        {error && (
          <Alert variant="destructive">
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>{alertMessage}</span>
              {status === 502 && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={pending}
                  onClick={() => void run(lastUrl.current)}
                >
                  Try again
                </Button>
              )}
            </AlertDescription>
          </Alert>
        )}
        <div className="space-y-2">
          <Label htmlFor="browse-url">Store page</Label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <SiteSuggestInput
              id="browse-url"
              registration={register("url")}
              value={watch("url")}
              onPick={pickSuggestion}
              placeholder="Store name or URL, e.g. anker or https://anker.com/collections/chargers"
              disabled={pending}
              invalid={Boolean(urlError)}
              describedBy={urlError ? "browse-url-error" : undefined}
              escapeGuard={escapeGuard}
            />
            <Button type="submit" disabled={pending} className="shrink-0">
              {pending && <Loader2 className="animate-spin" aria-hidden="true" />}
              {pending ? "Finding products…" : "Find products"}
            </Button>
          </div>
          {urlError && (
            <p id="browse-url-error" role="alert" className="text-sm text-destructive">
              {urlError}
            </p>
          )}
        </div>
      </form>
      {empty && (
        <Alert>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            <span>{EMPTY_RESULT_MESSAGE}</span>
            <Button type="button" variant="outline" size="sm" onClick={onUseProductTab}>
              Add a product URL
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {pending && (
        <div
          className="grid min-h-0 flex-1 grid-cols-1 gap-4 overflow-y-auto sm:grid-cols-2 lg:grid-cols-3"
          data-testid="discovery-skeleton"
          aria-hidden="true"
        >
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="space-y-2 rounded-lg border p-3">
              <Skeleton className="aspect-square w-full" />
              <Skeleton className="h-4 w-3/4" />
              <Skeleton className="h-4 w-1/3" />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
