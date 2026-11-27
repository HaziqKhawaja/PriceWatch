import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { renderWithProviders } from "@/test/utils";
import { ScrapeStatusBadge, type ScrapeStatusBadgeProps } from "./ScrapeStatusBadge";

const renderBadge = (props: ScrapeStatusBadgeProps) =>
  renderWithProviders(
    <TooltipProvider>
      <ScrapeStatusBadge {...props} />
    </TooltipProvider>,
  );

describe("ScrapeStatusBadge", () => {
  it("renders nothing when ok or missing", () => {
    const { container } = renderBadge({ status: "ok" });
    expect(container).toBeEmptyDOMElement();
    const again = renderBadge({ status: undefined });
    expect(again.container).toBeEmptyDOMElement();
  });

  it.each([
    ["blocked", "Blocked by site"],
    ["disallowed", "Disallowed by robots.txt"],
    ["fetch_failed", "Fetch failing"],
    ["parse_failed", "Can't read page"],
  ] as const)("labels %s as %s", (status, label) => {
    renderBadge({ status });
    expect(screen.getByText(label)).toBeInTheDocument();
  });

  it("uses scrape_error as the tooltip, falling back to the code", async () => {
    renderBadge({ status: "blocked", error: "403 from store", code: "blocked" });
    await userEvent.tab();
    expect(await screen.findByRole("tooltip")).toHaveTextContent("403 from store");
  });

  it("falls back to the code when there is no error text", async () => {
    renderBadge({ status: "parse_failed", error: null, code: "no_price" });
    await userEvent.tab();
    expect(await screen.findByRole("tooltip")).toHaveTextContent("no_price");
  });
});
