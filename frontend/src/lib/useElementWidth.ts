import { useCallback, useRef, useState } from "react";

/**
 * Tracks an element's content width with ResizeObserver. Returns a callback ref and the
 * measured width (null until measured, or always null where ResizeObserver is unavailable).
 * React 18 ignores callback-ref cleanup returns, so the observer is kept in a ref and
 * disconnected when the ref is detached (called with null) or re-attached.
 */
export function useElementWidth<T extends HTMLElement>(): [
  (node: T | null) => void,
  number | null,
] {
  const [width, setWidth] = useState<number | null>(null);
  const observerRef = useRef<ResizeObserver | null>(null);
  const ref = useCallback((node: T | null) => {
    observerRef.current?.disconnect();
    observerRef.current = null;
    if (!node || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      const next = Math.floor(entry.contentRect.width);
      if (next > 0) setWidth(next);
    });
    observer.observe(node);
    observerRef.current = observer;
  }, []);
  return [ref, width];
}
