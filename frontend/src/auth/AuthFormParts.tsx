import type { ReactNode } from "react";
import { Loader2, TrendingDown } from "lucide-react";
import type { UseFormRegisterReturn } from "react-hook-form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";

export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 bg-background p-4">
      <div className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
        <TrendingDown className="h-6 w-6 text-primary" aria-hidden="true" />
        PriceWatch
      </div>
      {children}
    </main>
  );
}

interface TextFieldProps {
  id: string;
  label: string;
  type: "email" | "password";
  autoComplete: string;
  registration: UseFormRegisterReturn;
  error?: string;
  /** Extra content rendered under the error (e.g. a link). */
  errorExtra?: ReactNode;
}

export function TextField({
  id,
  label,
  type,
  autoComplete,
  registration,
  error,
  errorExtra,
}: TextFieldProps) {
  const errorId = `${id}-error`;
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type={type}
        autoComplete={autoComplete}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        {...registration}
      />
      {error && (
        <p id={errorId} className="text-sm text-destructive">
          {error}
          {errorExtra}
        </p>
      )}
    </div>
  );
}

export function SubmitButton({
  pending,
  children,
}: {
  pending: boolean;
  children: ReactNode;
}) {
  return (
    <Button type="submit" className="w-full" disabled={pending}>
      {pending && <Loader2 className="animate-spin" aria-hidden="true" />}
      {children}
    </Button>
  );
}
