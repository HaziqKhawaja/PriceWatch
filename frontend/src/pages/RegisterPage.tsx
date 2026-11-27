import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router";
import { z } from "@/lib/zod";
import { useRegister } from "@/api/queries/auth";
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

const schema = z
  .object({
    email: emailSchema,
    password: z
      .string()
      .min(8, "Password must be at least 8 characters")
      .max(72, "Password must be at most 72 characters"),
    confirm: z.string().min(1, "Confirm your password"),
  })
  .refine((v) => v.password === v.confirm, {
    path: ["confirm"],
    message: "Passwords do not match",
  });
type FormValues = z.infer<typeof schema>;

export function RegisterPage() {
  useDocumentTitle("Create account");
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const registerUser = useRegister();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });
  const [formError, setFormError] = useState<string | null>(null);
  const next = searchParams.get("next");
  const loginLink = `/login${nextQuery(next)}`;

  const onSubmit = ({ email, password }: FormValues) => {
    setFormError(null);
    registerUser.mutate(
      { email, password },
      {
        onSuccess: () => navigate(safeNext(next), { replace: true }),
        onError: (error) => {
          if (error.status === 409) {
            setError(
              "email",
              { message: "An account with this email already exists" },
              { shouldFocus: true },
            );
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
      },
    );
  };

  const emailTaken = errors.email?.message?.startsWith("An account with this email");

  return (
    <AuthLayout>
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>
            <h1>Create your account</h1>
          </CardTitle>
          <CardDescription>Track prices and get alerted when they drop.</CardDescription>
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
              errorExtra={
                emailTaken && (
                  <>
                    {" "}
                    <Link
                      to={loginLink}
                      className="font-medium underline underline-offset-4"
                    >
                      Log in instead
                    </Link>
                  </>
                )
              }
            />
            <TextField
              id="password"
              label="Password"
              type="password"
              autoComplete="new-password"
              registration={register("password")}
              error={errors.password?.message}
            />
            <TextField
              id="confirm"
              label="Confirm password"
              type="password"
              autoComplete="new-password"
              registration={register("confirm")}
              error={errors.confirm?.message}
            />
            <SubmitButton pending={registerUser.isPending}>Create account</SubmitButton>
          </form>
          <p className="mt-4 text-center text-sm text-muted-foreground">
            Already have an account?{" "}
            <Link
              to={loginLink}
              className="font-medium text-primary underline-offset-4 hover:underline"
            >
              Sign in
            </Link>
          </p>
        </CardContent>
      </Card>
    </AuthLayout>
  );
}
