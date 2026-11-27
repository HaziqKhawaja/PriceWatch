import { act, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { toast } from "sonner";
import { api } from "@/api/client";
import { meQueryKey } from "@/api/queries/auth";
import { server } from "@/test/server";
import { renderWithProviders } from "@/test/utils";
import { AuthBridge } from "./AuthBridge";

vi.mock("sonner", () => ({ toast: vi.fn() }));

function Where() {
  const location = useLocation();
  return <div data-testid="where">{location.pathname + location.search}</div>;
}

function renderBridge(route: string) {
  return renderWithProviders(
    <>
      <AuthBridge />
      <Routes>
        <Route path="*" element={<Where />} />
      </Routes>
    </>,
    { route },
  );
}

const unauthorized = () =>
  server.use(
    http.get("*/api/v1/watches", () =>
      HttpResponse.json({ detail: "x" }, { status: 401 }),
    ),
  );

describe("AuthBridge", () => {
  beforeEach(() => vi.mocked(toast).mockClear());

  it("on 401 clears the cache, nulls me, redirects with next and toasts", async () => {
    unauthorized();
    const { queryClient } = renderBridge("/products/3?tab=history");
    queryClient.setQueryData(meQueryKey, { id: 1, email: "a@b.c" });
    queryClient.setQueryData(["watches"], [1]);

    await act(async () => {
      await api.GET("/api/v1/watches");
    });

    await waitFor(() =>
      expect(screen.getByTestId("where")).toHaveTextContent(
        `/login?next=${encodeURIComponent("/products/3?tab=history")}`,
      ),
    );
    expect(queryClient.getQueryData(meQueryKey)).toBeNull();
    expect(queryClient.getQueryData(["watches"])).toBeUndefined();
    expect(toast).toHaveBeenCalledWith("Your session expired. Please sign in again.");
  });

  it.each(["/login", "/register"])("does nothing on %s", async (path) => {
    unauthorized();
    const { queryClient } = renderBridge(path);
    queryClient.setQueryData(["watches"], [1]);
    await act(async () => {
      await api.GET("/api/v1/watches");
    });
    expect(screen.getByTestId("where")).toHaveTextContent(path);
    expect(queryClient.getQueryData(["watches"])).toEqual([1]);
    expect(toast).not.toHaveBeenCalled();
  });

  it("uses the current location at the time of the 401", async () => {
    unauthorized();
    renderBridge("/a");
    await act(async () => {
      await api.GET("/api/v1/watches");
    });
    expect(screen.getByTestId("where")).toHaveTextContent(
      `/login?next=${encodeURIComponent("/a")}`,
    );
  });

  it("unregisters the handler on unmount", async () => {
    unauthorized();
    const { unmount, queryClient } = renderBridge("/a");
    queryClient.setQueryData(["watches"], [1]);
    unmount();
    await api.GET("/api/v1/watches");
    expect(toast).not.toHaveBeenCalled();
    expect(queryClient.getQueryData(["watches"])).toEqual([1]);
  });
});
