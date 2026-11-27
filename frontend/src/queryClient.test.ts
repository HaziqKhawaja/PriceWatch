import { createQueryClient } from "./queryClient";

describe("createQueryClient", () => {
  it("applies spec defaults", () => {
    const opts = createQueryClient().getDefaultOptions();
    expect(opts.queries?.staleTime).toBe(30_000);
    expect(opts.queries?.refetchOnWindowFocus).toBe(true);
    expect(opts.mutations?.retry).toBe(false);
  });

  it("retries once, never on 4xx", () => {
    const retry = createQueryClient().getDefaultOptions().queries?.retry as (
      n: number,
      e: unknown,
    ) => boolean;
    expect(retry(0, { status: 404 })).toBe(false);
    expect(retry(0, new Error("x"))).toBe(true);
    expect(retry(1, new Error("x"))).toBe(false);
    expect(retry(0, { status: 500 })).toBe(true);
  });
});
