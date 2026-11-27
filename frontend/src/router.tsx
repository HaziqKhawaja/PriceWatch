import { createBrowserRouter, type RouteObject } from "react-router";
import { RedirectIfAuthed } from "@/auth/RedirectIfAuthed";
import { RequireAuth } from "@/auth/RequireAuth";
import { RouteErrorPage } from "@/components/ErrorBoundary";
import { AppShell } from "@/components/layout/AppShell";
import { AddProductDialogProvider } from "@/components/products/AddProductDialogProvider";
import { RootLayout } from "@/components/layout/RootLayout";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { NotificationsPage } from "@/pages/NotificationsPage";
import { ProductPage } from "@/pages/ProductPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { WatchlistPage } from "@/pages/WatchlistPage";

export const routes: RouteObject[] = [
  {
    element: <RootLayout />,
    errorElement: <RouteErrorPage />,
    children: [
      {
        element: <RedirectIfAuthed />,
        children: [
          { path: "/login", element: <LoginPage /> },
          { path: "/register", element: <RegisterPage /> },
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
              { index: true, element: <WatchlistPage /> },
              { path: "/products/:productId", element: <ProductPage /> },
              { path: "/notifications", element: <NotificationsPage /> },
            ],
          },
        ],
      },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

export function createAppRouter() {
  return createBrowserRouter(routes);
}
