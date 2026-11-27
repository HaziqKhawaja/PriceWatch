import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { WatchSummary } from "@/api/queries/watches";
import { renderWithProviders } from "@/test/utils";
import { WatchRowMenu } from "./WatchRowMenu";

const watch = {
  id: 1,
  product_id: 101,
  product: { id: 101, title: "Acme Kettle" },
  target_price: "35.00",
  notify_on_restock: true,
  webhook_url: "https://hook.example/x",
  active: true,
} as unknown as WatchSummary;

describe("WatchRowMenu", () => {
  it("opens the edit sheet filled with the row's values", async () => {
    const user = userEvent.setup();
    renderWithProviders(<WatchRowMenu watch={watch} />);
    await user.click(screen.getByRole("button", { name: "Actions for Acme Kettle" }));
    await user.click(await screen.findByRole("menuitem", { name: "Edit watch" }));
    expect(await screen.findByRole("dialog", { name: "Edit watch" })).toBeInTheDocument();
    expect(screen.getByLabelText("Target price")).toHaveValue("35.00");
    expect(screen.getByLabelText("Webhook URL")).toHaveValue("https://hook.example/x");
    expect(screen.getByRole("switch", { name: "Restock alerts" })).toBeChecked();
  });
});
