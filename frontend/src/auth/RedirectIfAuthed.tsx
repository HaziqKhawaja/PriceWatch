import { Navigate, Outlet, useSearchParams } from "react-router";
import { useMe } from "@/api/queries/auth";
import { FullPageSpinner } from "@/components/FullPageSpinner";
import { safeNext } from "./safeNext";

/** Guard for /login and /register: signed-in users are sent on to their `next` target. */
export function RedirectIfAuthed() {
  const { data, isPending } = useMe();
  const [searchParams] = useSearchParams();

  if (isPending) return <FullPageSpinner />;
  if (data) return <Navigate to={safeNext(searchParams.get("next"))} replace />;
  return <Outlet />;
}
