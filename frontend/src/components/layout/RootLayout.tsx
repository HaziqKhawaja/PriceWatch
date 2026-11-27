import { Outlet } from "react-router";
import { AuthBridge } from "@/auth/AuthBridge";

/** Top-level route element: wires 401 handling into the router, then renders the matched route. */
export function RootLayout() {
  return (
    <>
      <AuthBridge />
      <Outlet />
    </>
  );
}
