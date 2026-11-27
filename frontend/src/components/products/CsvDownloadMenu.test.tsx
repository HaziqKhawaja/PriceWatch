import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/test/utils";
import { CsvDownloadMenu } from "./CsvDownloadMenu";

async function open() {
  await userEvent.click(screen.getByRole("button", { name: "Download CSV" }));
}

describe("CsvDownloadMenu", () => {
  it("links to same-origin CSV exports for 90d", async () => {
    renderWithProviders(<CsvDownloadMenu productId={5} rangeKey="90d" />);
    await open();
    expect(screen.getByText("Range: 90D")).toBeInTheDocument();
    const raw = screen.getByRole("menuitem", { name: "Raw snapshots" });
    const norm = screen.getByRole("menuitem", { name: "Daily normalized" });
    expect(raw).toHaveAttribute("href", "/api/v1/products/5/history.csv?days=90");
    expect(norm).toHaveAttribute(
      "href",
      "/api/v1/products/5/history.csv?days=90&normalized=true",
    );
    expect(raw.tagName).toBe("A");
    expect(raw).toHaveAttribute("download");
  });

  it("omits days for the all range", async () => {
    renderWithProviders(<CsvDownloadMenu productId={5} rangeKey="all" />);
    await open();
    expect(screen.getByText("Range: All")).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Raw snapshots" })).toHaveAttribute(
      "href",
      "/api/v1/products/5/history.csv",
    );
    expect(screen.getByRole("menuitem", { name: "Daily normalized" })).toHaveAttribute(
      "href",
      "/api/v1/products/5/history.csv?normalized=true",
    );
  });
});
