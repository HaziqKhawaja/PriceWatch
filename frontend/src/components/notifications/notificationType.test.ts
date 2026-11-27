import { Bell, PackageCheck, TrendingDown } from "lucide-react";
import { describe, expect, it } from "vitest";
import { notificationPresentation } from "./notificationType";

describe("notificationPresentation", () => {
  it("maps known and unknown types", () => {
    expect(notificationPresentation("price_drop")).toMatchObject({
      label: "Price drop",
      Icon: TrendingDown,
    });
    expect(notificationPresentation("restock")).toMatchObject({
      label: "Back in stock",
      Icon: PackageCheck,
    });
    expect(notificationPresentation("???")).toMatchObject({ label: "Alert", Icon: Bell });
  });
});
