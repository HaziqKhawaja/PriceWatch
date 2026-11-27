import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router";
import { z } from "@/lib/zod";
import { useLogin } from "@/api/queries/auth";
import { AuthLayout, SubmitButton, TextField } from "@/auth/AuthFormParts";
import { emailSchema } from "@/auth/emailSchema";
import { nextQuery, safeNext } from "@/auth/safeNext";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

const schema = z.object({
  email: emailSchema,
  password: z.string().min(1, "Enter your password"),
});
type FormValues = z.infer<typeof schema>;

export function LoginPage() {
  useDocumentTitle("Log in");
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const login = useLogin();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });
  const [formError, setFormError] = useState<string | null>(null);
  const next = searchParams.get("next");

  const onSubmit = (values: FormValues) => {
    setFormError(null);
    login.mutate(values, {
      onSuccess: () => navigate(safeNext(next), { replace: true }),
      onError: (error) => {
        if (error.status === 401) {
          setFormError("Incorrect email or password");
          return;
        }
        const fields = (["email", "password"] as const).filter(
          (f) => error.fieldErrors[f],
        );
        if (fields.length === 0) {
          setFormError(error.message);
          return;
        }
        for (const field of fields) {
          setError(field, { message: error.fieldErrors[field] }, { shouldFocus: true });
        }
      },
    });
  };

  return (
    <AuthLayout>
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>
            <h1>Sign in</h1>
          </CardTitle>
          <CardDescription>Welcome back. Sign in to see your watchlist.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4">
            {formError && (
              <Alert variant="destructive">
                <AlertDescription>{formError}</AlertDescription>
              </Alert>
            )}
            <TextField
              id="email"
              label="Email"
              type="email"
              autoComplete="email"
              registration={register("email")}
              error={errors.email?.message}
            />
            <TextField
              id="password"
              label="Password"
              type="password"
              autoComplete="current-password"
              registration={register("password")}
              error={errors.password?.message}
            />
            <SubmitButton pending={login.isPending}>Sign in</SubmitButton>
          </form>
          <p className="mt-4 text-center text-sm text-muted-foreground">
            No account?{" "}
            <Link
              to={`/register${nextQuery(next)}`}
              className="font-medium text-primary underline-offset-4 hover:underline"
            >
              Create one
            </Link>
          </p>
        </CardContent>
      </Card>
    </AuthLayout>
  );
}
