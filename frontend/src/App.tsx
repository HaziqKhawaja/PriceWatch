import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { Monitor, Moon, Sun } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Toaster } from "@/components/ui/sonner";
import { useTheme, type Theme } from "@/lib/theme";
import { createQueryClient } from "@/queryClient";

class ApiStatusError extends Error {
  constructor(public status: number) {
    super(`HTTP ${status}`);
  }
}

type Status = { kind: "signed-in"; email: string } | { kind: "signed-out" };

async function fetchStatus(): Promise<Status> {
  const { data, response } = await api.GET("/api/v1/auth/me");
  if (data) return { kind: "signed-in", email: data.email };
  if (response.status === 401) return { kind: "signed-out" };
  throw new ApiStatusError(response.status);
}

const THEME_CYCLE: Record<Theme, Theme> = {
  light: "dark",
  dark: "system",
  system: "light",
};
const THEME_ICON = { light: Sun, dark: Moon, system: Monitor } as const;

function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const Icon = THEME_ICON[theme];
  return (
    <Button
      variant="outline"
      size="icon"
      aria-label={`Theme: ${theme}. Switch theme`}
      onClick={() => setTheme(THEME_CYCLE[theme])}
    >
      <Icon className="h-4 w-4" />
    </Button>
  );
}

function ApiStatus() {
  const { data, isPending, isError } = useQuery({
    queryKey: ["me"],
    queryFn: fetchStatus,
    retry: false,
  });

  if (isPending) return <Skeleton className="h-5 w-56" aria-label="Checking API" />;
  if (isError) return <Badge variant="destructive">API unreachable</Badge>;
  return (
    <Badge variant="secondary">
      {data.kind === "signed-in"
        ? `API reachable — signed in as ${data.email}`
        : "API reachable — not signed in"}
    </Badge>
  );
}

export function App() {
  const [queryClient] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <main className="flex min-h-screen items-center justify-center p-4">
        <Card className="w-full max-w-md">
          <CardHeader className="flex-row items-start justify-between space-y-0">
            <div className="space-y-1.5">
              <CardTitle className="text-2xl font-semibold">PriceWatch</CardTitle>
              <CardDescription>Track prices. Get alerted when they drop.</CardDescription>
            </div>
            <ThemeToggle />
          </CardHeader>
          <CardContent>
            <ApiStatus />
          </CardContent>
        </Card>
      </main>
      <Toaster />
    </QueryClientProvider>
  );
}
