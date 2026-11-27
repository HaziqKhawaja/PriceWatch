import { Navigate, Outlet, useLocation } from "react-router";
import { AlertCircle } from "lucide-react";
import { useMe } from "@/api/queries/auth";
import { FullPageSpinner } from "@/components/FullPageSpinner";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export function RequireAuth() {
  const { data, isPending, isError, error, refetch, isFetching } = useMe();
  const location = useLocation();

  if (isPending) return <FullPageSpinner />;

  if (isError) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-4">
        <Card className="w-full max-w-sm" role="alert">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <AlertCircle className="h-5 w-5 text-destructive" aria-hidden="true" />
              Couldn&apos;t load your account
            </CardTitle>
            <CardDescription>{error.message}</CardDescription>
          </CardHeader>
          <CardContent>
            <Button onClick={() => void refetch()} disabled={isFetching}>
              Retry
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  if (data === null) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }

  return <Outlet />;
}
