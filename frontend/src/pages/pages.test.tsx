import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/test/utils";
import { NotFoundPage } from "./NotFoundPage";
import { NotificationsPage } from "./NotificationsPage";
import { ProductPage } from "./ProductPage";
import { WatchlistPage } from "./WatchlistPage";

describe("pages", () => {
  it("NotFoundPage links home", () => {
    renderWithProviders(<NotFoundPage />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByRole("link")).toHaveAttribute("href", "/");
  });

  it("placeholders render their titles", () => {
    renderWithProviders(
      <Routes>
        <Route path="/" element={<WatchlistPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/products/:productId" element={<ProductPage />} />
      </Routes>,
    );
    expect(screen.getByRole("heading", { name: "Watchlist" })).toBeInTheDocument();
  });

  it("other placeholders", () => {
    renderWithProviders(
      <Routes>
        <Route path="/notifications" element={<NotificationsPage />} />
      </Routes>,
      { route: "/notifications" },
    );
    expect(screen.getByRole("heading", { name: "Alerts" })).toBeInTheDocument();
  });

  it("ProductPage title", () => {
    renderWithProviders(
      <Routes>
        <Route path="/products/:productId" element={<ProductPage />} />
      </Routes>,
      { route: "/products/7" },
    );
    expect(screen.getByRole("heading", { name: "Product" })).toBeInTheDocument();
  });
});
