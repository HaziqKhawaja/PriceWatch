import { useNavigate } from "react-router";
import { useLogout } from "@/api/queries/auth";

/** Returns a function that logs out (cache is cleared by useLogout) and then goes to /login. */
export function useLogoutAction(): () => void {
  const navigate = useNavigate();
  const { mutateAsync } = useLogout();
  return () => {
    // Navigate regardless of the outcome: the session is cleared client-side either way.
    void mutateAsync()
      .catch(() => undefined)
      .finally(() => navigate("/login", { replace: true }));
  };
}
