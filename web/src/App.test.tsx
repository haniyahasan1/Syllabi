import { render, screen } from "@testing-library/react";
import { App } from "./App";

describe("App", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows 'ok' when the API health check succeeds", async () => {
    // Stub fetch so the test never needs a running API.
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 200 }));
    render(<App />);
    expect(await screen.findByText("ok")).toBeTruthy();
  });

  it("shows 'down' when the API is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("network error"));
    render(<App />);
    expect(await screen.findByText("down")).toBeTruthy();
  });
});
