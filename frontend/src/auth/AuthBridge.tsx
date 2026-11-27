import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router";
import { toast } from "sonner";
import { setUnauthorizedHandler } from "@/api/client";
import { meQueryKey } from "@/api/queries/auth";

const AUTH_PATHS = new Set(["/login", "/register"]);

/**
 * Connects the API client's 401 handling to React: clears cached data, marks the
 * user signed out and redirects to /login (remembering where they were).
 */
export function AuthBridge() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const locationRef = useRef(location);
  locationRef.current = location;

  useEffect(() => {
    setUnauthorizedHandler(() => {
      const { pathname, search } = locationRef.current;
      if (AUTH_PATHS.has(pathname)) return;
      queryClient.clear();
      queryClient.setQueryData(meQueryKey, null);
      navigate(`/login?next=${encodeURIComponent(pathname + search)}`, { replace: true });
      toast("Your session expired. Please sign in again.");
    });
    return () => setUnauthorizedHandler(() => {});
  }, [queryClient, navigate]);

  return null;
}
