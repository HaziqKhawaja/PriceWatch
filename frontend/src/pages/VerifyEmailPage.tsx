import { useEffect, useRef } from "react";
import { Link, useSearchParams } from "react-router";
import { Loader2 } from "lucide-react";
import { useVerifyEmail } from "@/api/queries/auth";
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

export const INVALID_VERIFY_LINK = "This verification link is invalid or has expired.";

export function VerifyEmailPage() {
  useDocumentTitle("Verify email");
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token");
  const verify = useVerifyEmail();
  // A verify token is reusable but the request should happen once per visit; the
  // ref survives React StrictMode's mount/unmount/mount in development.
  const started = useRef(false);

  useEffect(() => {
    if (!token || started.current) return;
    started.current = true;
    verify.mutate(token);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const error = !token
    ? INVALID_VERIFY_LINK
    : verify.isError
      ? verify.error.message
      : null;

  return (
    <AuthLayout>
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>
            <h1>
              {error
                ? "Could not verify"
                : verify.isSuccess
                  ? "Email verified"
                  : "Verifying…"}
            </h1>
          </CardTitle>
          {verify.isSuccess && (
            <CardDescription>
              Your email address is confirmed. You can now turn on email alerts for your
              watches.
            </CardDescription>
          )}
        </CardHeader>
        <CardContent className="space-y-4">
          {error ? (
            <Alert variant="destructive">
              <AlertDescription>
                {error} Sign in and choose &ldquo;Send verification email&rdquo; from the
                account menu to get a new link.
              </AlertDescription>
            </Alert>
          ) : (
            !verify.isSuccess && (
              <p
                role="status"
                className="flex items-center gap-2 text-sm text-muted-foreground"
              >
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                Checking your link
              </p>
            )
          )}
          <Button asChild variant={verify.isSuccess ? "default" : "outline"}>
            <Link to="/">Go to watchlist</Link>
          </Button>
        </CardContent>
      </Card>
    </AuthLayout>
  );
}
