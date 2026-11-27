import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useElementWidth } from "./useElementWidth";

function Probe() {
  const [ref, width] = useElementWidth<HTMLDivElement>();
  return <div ref={ref}>{width === null ? "unmeasured" : `w=${width}`}</div>;
}

afterEach(() => vi.unstubAllGlobals());

describe("useElementWidth", () => {
  it("stays null without ResizeObserver", () => {
    vi.stubGlobal("ResizeObserver", undefined);
    render(<Probe />);
    expect(screen.getByText("unmeasured")).toBeInTheDocument();
  });

  it("reports the observed width and disconnects on unmount", () => {
    let callback!: ResizeObserverCallback;
    const disconnect = vi.fn();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(cb: ResizeObserverCallback) {
          callback = cb;
        }
        observe() {}
        disconnect = disconnect;
      },
    );
    const { unmount } = render(<Probe />);
    act(() =>
      callback(
        [{ contentRect: { width: 0 } } as ResizeObserverEntry],
        {} as ResizeObserver,
      ),
    );
    expect(screen.getByText("unmeasured")).toBeInTheDocument();
    act(() =>
      callback(
        [{ contentRect: { width: 312.7 } } as ResizeObserverEntry],
        {} as ResizeObserver,
      ),
    );
    expect(screen.getByText("w=312")).toBeInTheDocument();
    unmount();
    expect(disconnect).toHaveBeenCalled();
  });
});
