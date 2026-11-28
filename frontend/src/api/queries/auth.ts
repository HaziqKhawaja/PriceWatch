import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { ApiRequestError, unwrap } from "@/api/request";
import type { components } from "@/api/schema";

export type User = components["schemas"]["UserRead"];

export interface Credentials {
  email: string;
  password: string;
}

export const meQueryKey = ["me"] as const;

/** Current user, or null when signed out (401). Other failures throw ApiRequestError. */
export async function fetchMe(): Promise<User | null> {
  try {
    return await unwrap(api.GET("/api/v1/auth/me"));
  } catch (error) {
    if (error instanceof ApiRequestError && error.status === 401) return null;
    throw error;
  }
}

async function postLogin({ email, password }: Credentials): Promise<void> {
  await unwrap(
    api.POST("/api/v1/auth/login", {
      body: { username: email, password, scope: "" },
      bodySerializer: (body) =>
        new URLSearchParams({
          username: body.username,
          password: body.password,
        }).toString(),
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
    }),
  );
}

async function loginAndLoadUser(credentials: Credentials): Promise<User> {
  await postLogin(credentials);
  const me = await fetchMe();
  if (!me) {
    throw new ApiRequestError({
      status: 401,
      message: "Signed in, but the session could not be read. Please try again.",
      fieldErrors: {},
    });
  }
  return me;
}

export function useMe() {
  return useQuery({ queryKey: meQueryKey, queryFn: fetchMe, staleTime: 5 * 60_000 });
}

/** Logs in (sets session cookies) and stores the user under ["me"]. */
export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation<User, ApiRequestError, Credentials>({
    mutationFn: loginAndLoadUser,
    onSuccess: (me) => queryClient.setQueryData(meQueryKey, me),
  });
}

/** Registers, then logs in with the same credentials. 409 = email already registered. */
export function useRegister() {
  const queryClient = useQueryClient();
  return useMutation<User, ApiRequestError, Credentials>({
    mutationFn: async (credentials) => {
      await unwrap(api.POST("/api/v1/auth/register", { body: credentials }));
      return loginAndLoadUser(credentials);
    },
    onSuccess: (me) => queryClient.setQueryData(meQueryKey, me),
  });
}

/** Clears the session server-side, then wipes all cached data (even if the request failed). */
export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation<void, ApiRequestError, void>({
    mutationFn: async () => {
      await unwrap(api.POST("/api/v1/auth/logout"));
    },
    onSettled: () => {
      queryClient.clear();
      queryClient.setQueryData(meQueryKey, null);
    },
  });
}

/** POST /auth/verify-email/send. Errors carry the server's `detail` (409, 429, 502, 503). */
export function useSendVerificationEmail() {
  return useMutation<void, ApiRequestError, void>({
    mutationFn: async () => {
      await unwrap(api.POST("/api/v1/auth/verify-email/send"));
    },
  });
}

/** POST /auth/verify-email (public). Refreshes ["me"] so the verified flag updates. */
export function useVerifyEmail() {
  const queryClient = useQueryClient();
  return useMutation<void, ApiRequestError, string>({
    mutationFn: async (token) => {
      await unwrap(api.POST("/api/v1/auth/verify-email", { body: { token } }));
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: meQueryKey }),
  });
}

export type UnsubscribeResult = components["schemas"]["UnsubscribeResult"];

/** POST /email/unsubscribe?token= (public). Turns off email alerts for the token's watch. */
export function useUnsubscribe() {
  return useMutation<UnsubscribeResult, ApiRequestError, string>({
    mutationFn: (token) =>
      unwrap(api.POST("/api/v1/email/unsubscribe", { params: { query: { token } } })),
  });
}
