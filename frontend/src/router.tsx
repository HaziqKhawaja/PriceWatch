import { createBrowserRouter, type RouteObject } from "react-router";
import { RedirectIfAuthed } from "@/auth/RedirectIfAuthed";
import { RequireAuth } from "@/auth/RequireAuth";
import { RouteErrorPage } from "@/components/ErrorBoundary";
import { AppShell } from "@/components/layout/AppShell";
import { AddProductDialogProvider } from "@/components/products/AddProductDialogProvider";
import { RootLayout } from "@/components/layout/RootLayout";
import { FullPageSpinner } from "@/components/FullPageSpinner";

// Pages load on demand so the initial bundle only carries the shell; Recharts
// (watchlist sparklines, product chart) lands in the chunks that need it.
const lazyPage = {
  login: () => import("@/pages/LoginPage").then((m) => ({ Component: m.LoginPage })),
  register: () =>
    import("@/pages/RegisterPage").then((m) => ({ Component: m.RegisterPage })),
  watchlist: () =>
    import("@/pages/WatchlistPage").then((m) => ({ Component: m.WatchlistPage })),
  product: () =>
    import("@/pages/ProductPage").then((m) => ({ Component: m.ProductPage })),
  notifications: () =>
    import("@/pages/NotificationsPage").then((m) => ({ Component: m.NotificationsPage })),
  verifyEmail: () =>
    import("@/pages/VerifyEmailPage").then((m) => ({ Component: m.VerifyEmailPage })),
  unsubscribe: () =>
    import("@/pages/UnsubscribePage").then((m) => ({ Component: m.UnsubscribePage })),
  notFound: () =>
    import("@/pages/NotFoundPage").then((m) => ({ Component: m.NotFoundPage })),
};

export const routes: RouteObject[] = [
  {
    element: <RootLayout />,
    errorElement: <RouteErrorPage />,
    hydrateFallbackElement: <FullPageSpinner />,
    children: [
      {
        element: <RedirectIfAuthed />,
        children: [
          { path: "/login", lazy: lazyPage.login },
          { path: "/register", lazy: lazyPage.register },
        ],
      },
      {
        element: <RequireAuth />,
        children: [
          {
            element: (
              <AddProductDialogProvider>
                <AppShell />
              </AddProductDialogProvider>
            ),
            children: [
              { index: true, lazy: lazyPage.watchlist },
              { path: "/products/:productId", lazy: lazyPage.product },
              { path: "/notifications", lazy: lazyPage.notifications },
            ],
          },
        ],
      },
      // Public: opened from email links, signed in or not.
      { path: "/verify-email", lazy: lazyPage.verifyEmail },
      { path: "/unsubscribe", lazy: lazyPage.unsubscribe },
      { path: "*", lazy: lazyPage.notFound },
    ],
  },
];

export function createAppRouter() {
  return createBrowserRouter(routes);
}
