import { Link, useSearchParams } from "react-router";
import { Loader2 } from "lucide-react";
import { useUnsubscribe } from "@/api/queries/auth";
import { AuthLayout } from "@/auth/AuthFormParts";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useDocumentTitle } from "@/lib/useDocumentTitle";

export const INVALID_UNSUBSCRIBE_LINK = "This unsubscribe link is invalid.";

export function UnsubscribePage() {
  useDocumentTitle("Unsubscribe");
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token");
  const unsubscribe = useUnsubscribe();

  // Nothing happens on load: mail scanners prefetch links, so the user confirms.
  const error = !token
    ? INVALID_UNSUBSCRIBE_LINK
    : unsubscribe.isError
      ? unsubscribe.error.message
      : null;
  const done = unsubscribe.isSuccess;
  const title = unsubscribe.data?.product_title;

  return (
    <AuthLayout>
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>
            <h1>
              {done
                ? title
                  ? `Email alerts are off for ${title}`
                  : "Email alerts are off"
                : error && !token
                  ? "Could not unsubscribe"
                  : "Stop email alerts for this product?"}
            </h1>
          </CardTitle>
          {!done && !error && (
            <CardDescription>
              You will still see alerts in PriceWatch. Email alerts for this product will
              stop.
            </CardDescription>
          )}
        </CardHeader>
        <CardContent className="space-y-4">
          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          {!done && token && (
            <Button
              disabled={unsubscribe.isPending}
              onClick={() => unsubscribe.mutate(token)}
            >
              {unsubscribe.isPending && (
                <Loader2 className="animate-spin" aria-hidden="true" />
              )}
              {unsubscribe.isError ? "Try again" : "Stop email alerts"}
            </Button>
          )}
          <Button asChild variant="outline">
            <Link to="/">Go to watchlist</Link>
          </Button>
        </CardContent>
      </Card>
    </AuthLayout>
  );
}
