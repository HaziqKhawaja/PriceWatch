import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/test/utils";
import { NotFoundPage } from "./NotFoundPage";
import { NotificationsPage } from "./NotificationsPage";

describe("pages", () => {
  it("NotFoundPage links home", () => {
    renderWithProviders(<NotFoundPage />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByRole("link")).toHaveAttribute("href", "/");
  });

  it("NotificationsPage placeholder renders its title", () => {
    renderWithProviders(<NotificationsPage />, { route: "/notifications" });
    expect(screen.getByRole("heading", { name: "Alerts" })).toBeInTheDocument();
  });
});
