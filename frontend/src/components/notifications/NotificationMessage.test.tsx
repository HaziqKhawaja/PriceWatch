import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { NotificationMessage } from "./NotificationMessage";

describe("NotificationMessage", () => {
  it("bolds a CAD price", () => {
    const { container } = render(
      <NotificationMessage
        message="Dropped to CA$29.99 at store"
        price="29.99"
        currency="CAD"
      />,
    );
    expect(container.querySelector("strong")?.textContent).toBe("CA$29.99");
  });
  it("does not match a USD-formatted price in a CAD message", () => {
    const { container } = render(
      <NotificationMessage message="Dropped to $29.99" price="29.99" currency="CAD" />,
    );
    expect(container.querySelector("strong")).toBeNull();
  });
});
