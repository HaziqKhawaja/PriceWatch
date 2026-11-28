import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ProductImage } from "./ProductImage";

describe("ProductImage", () => {
  it("renders a lazy image", () => {
    render(<ProductImage src="/api/v1/images/abc" alt="Widget" size="sm" />);
    const img = screen.getByRole("img", { name: "Widget" });
    expect(img).toHaveAttribute("src", "/api/v1/images/abc");
    expect(img).toHaveAttribute("loading", "lazy");
    expect(img).toHaveAttribute("decoding", "async");
    expect(screen.queryByTestId("product-image-placeholder")).not.toBeInTheDocument();
  });

  it("shows a labelled placeholder when there is no src", () => {
    render(<ProductImage src={null} alt="Widget" size="md" />);
    expect(screen.getByRole("img", { name: "Widget" })).toBe(
      screen.getByTestId("product-image-placeholder"),
    );
  });

  it("hides the placeholder from assistive tech when decorative", () => {
    render(<ProductImage src="" alt="" size="lg" fit="contain" />);
    expect(screen.getByTestId("product-image-placeholder")).toHaveAttribute(
      "aria-hidden",
      "true",
    );
  });

  it("falls back to the placeholder on error and resets when src changes", () => {
    const { rerender, container } = render(
      <ProductImage src="/api/v1/images/a" alt="" size="sm" />,
    );
    fireEvent.error(container.querySelector("img")!);
    expect(screen.getByTestId("product-image-placeholder")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    rerender(<ProductImage src="/api/v1/images/b" alt="" size="sm" />);
    expect(container.querySelector("img")).toHaveAttribute("src", "/api/v1/images/b");
  });
});
