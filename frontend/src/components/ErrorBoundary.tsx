import { Component, type ErrorInfo, type ReactNode } from "react";
import { isRouteErrorResponse, Link, useRouteError } from "react-router";
import { Button } from "@/components/ui/button";

function ErrorCard({ children }: { children?: ReactNode }) {
  return (
    <div
      role="alert"
      className="flex min-h-screen items-center justify-center bg-background p-4"
    >
      <div className="w-full max-w-md space-y-4 rounded-lg border bg-card p-8 text-center text-card-foreground shadow-sm">
        <h1 className="text-xl font-semibold tracking-tight">Something went wrong</h1>
        <p className="text-sm text-muted-foreground">
          An unexpected error occurred. Reloading the page usually fixes it.
        </p>
        <div className="flex justify-center gap-2">
          <Button onClick={() => window.location.reload()}>Reload</Button>
          {children}
        </div>
      </div>
    </div>
  );
}

interface State {
  hasError: boolean;
}

export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Unhandled UI error", error, info.componentStack);
  }

  render() {
    return this.state.hasError ? <ErrorCard /> : this.props.children;
  }
}

/** errorElement for the router. */
export function RouteErrorPage() {
  const error = useRouteError();
  if (isRouteErrorResponse(error))
    console.error("Route error", error.status, error.statusText);
  else console.error("Route error", error);
  return (
    <ErrorCard>
      <Button variant="outline" asChild>
        <Link to="/">Go home</Link>
      </Button>
    </ErrorCard>
  );
}
