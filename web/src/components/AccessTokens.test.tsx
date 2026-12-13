import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { makeQueryClient } from "../App";
import type { CreatedPersonalToken, PersonalToken } from "../api/types";
import { AccessTokens, desktopConfig } from "./AccessTokens";

function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(body === null ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

const existing: PersonalToken = {
  id: "t1",
  name: "Laptop",
  prefix: "syl_AbCd1234",
  created_at: "2027-03-01T12:00:00Z",
  expires_at: "2027-05-30T12:00:00Z",
  last_used_at: null,
};

const created: CreatedPersonalToken = {
  ...existing,
  id: "t2",
  name: "Claude Desktop",
  prefix: "syl_ZyXw9876",
  token: "syl_ZyXw9876-the-full-secret-token",
};

/** Answers each (method, path) the component calls; records every request. */
function mockApi(handler: (method: string, path: string) => Response) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = String(input).replace(/^\/api/, "");
    return handler(init?.method ?? "GET", path);
  });
}

function renderTokens() {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <AccessTokens />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("AccessTokens", () => {
  it("lists tokens by name and prefix, never the full token", async () => {
    mockApi(() => json({ items: [existing], next_cursor: null }));
    renderTokens();

    const list = await screen.findByRole("list", { name: "Your access tokens" });
    expect(within(list).getByText("Laptop")).toBeInTheDocument();
    expect(within(list).getByText("syl_AbCd1234…")).toBeInTheDocument();
    expect(within(list).getByText(/never used/)).toBeInTheDocument();
  });

  it("shows a new token once, with a ready-to-paste Claude Desktop config", async () => {
    const fetchMock = mockApi((method) =>
      method === "POST" ? json(created, 201) : json({ items: [], next_cursor: null }),
    );
    const user = userEvent.setup();
    renderTokens();

    await user.click(await screen.findByRole("button", { name: "Create token" }));

    const shown = await screen.findByRole("status");
    expect(within(shown).getByLabelText(/Access token for/)).toHaveValue(created.token);
    expect(within(shown).getByLabelText("Claude Desktop configuration")).toHaveTextContent(created.token);
    const post = fetchMock.mock.calls.find((c) => c[1]?.method === "POST");
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ name: "Claude Desktop" });

    // The list shows the new token by prefix; after "Done" the full token is gone from the page.
    expect(screen.getByText("syl_ZyXw9876…")).toBeInTheDocument();
    await user.click(within(shown).getByRole("button", { name: "Done" }));
    expect(screen.queryByDisplayValue(created.token)).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain(created.token);
  });

  it("revokes a token and removes it from the list", async () => {
    const fetchMock = mockApi((method) =>
      method === "DELETE" ? json(null, 204) : json({ items: [existing], next_cursor: null }),
    );
    const user = userEvent.setup();
    renderTokens();

    await user.click(await screen.findByRole("button", { name: "Revoke Laptop" }));

    await waitFor(() => expect(screen.queryByText("Laptop")).not.toBeInTheDocument());
    const del = fetchMock.mock.calls.find((c) => c[1]?.method === "DELETE");
    expect(String(del?.[0])).toBe("/api/tokens/t1");
  });

  it("explains when the token cap is reached", async () => {
    mockApi((method) =>
      method === "POST"
        ? json({ detail: "You already have 10 access tokens. Revoke one first." }, 409)
        : json({ items: [], next_cursor: null }),
    );
    const user = userEvent.setup();
    renderTokens();

    await user.click(await screen.findByRole("button", { name: "Create token" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("You already have 10 access tokens.");
  });

  it("builds a config that runs the MCP server with the token and API address", () => {
    const config = JSON.parse(desktopConfig("syl_x", "http://localhost:5173/api"));
    expect(config.mcpServers.syllabi.args).toEqual(["--directory", "/path/to/Syllabi/mcp", "run", "syllabi-mcp"]);
    expect(config.mcpServers.syllabi.env).toEqual({
      SYLLABI_API_URL: "http://localhost:5173/api",
      SYLLABI_TOKEN: "syl_x",
    });
  });
});
