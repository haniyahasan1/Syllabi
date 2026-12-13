import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { makeQueryClient } from "../App";
import type { Answer } from "../api/types";
import { AuthProvider } from "../auth/AuthProvider";
import { AnswerView, AskPage } from "./AskPage";
import { SignInPage } from "./SignInPage";

function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

function renderWithApp(ui: ReactNode) {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <AuthProvider>
        <MemoryRouter>{ui}</MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

/** Route fetch calls by URL so each test describes only the API answers it needs. */
function mockApi(routes: Record<string, () => Response>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    const match = Object.keys(routes).find((path) => url.startsWith(`/api${path}`));
    return match ? routes[match]!() : json({ detail: "not mocked" }, 404);
  });
}

afterEach(() => vi.restoreAllMocks());

describe("SignInPage", () => {
  it("requests a code, then signs in with it", async () => {
    const fetchMock = mockApi({
      "/auth/refresh": () => json({ detail: "No session" }, 401),
      "/auth/request-code": () => json({ detail: "sent" }, 202),
      "/auth/verify": () => json({ access_token: "tok", expires_in: 900 }),
    });
    const user = userEvent.setup();
    renderWithApp(<SignInPage />);

    await user.type(await screen.findByLabelText("Email address"), "maya@example.edu");
    await user.click(screen.getByRole("button", { name: "Send sign-in code" }));
    await user.type(await screen.findByLabelText("Sign-in code"), "123456");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    const verify = fetchMock.mock.calls.find((c) => String(c[0]).endsWith("/auth/verify"));
    expect(JSON.parse(String(verify?.[1]?.body))).toEqual({ email: "maya@example.edu", code: "123456" });
  });

  it("shows the wait time when code requests are rate limited", async () => {
    mockApi({
      "/auth/refresh": () => json({ detail: "No session" }, 401),
      "/auth/request-code": () => json({ detail: "Too many requests." }, 429, { "Retry-After": "300" }),
    });
    const user = userEvent.setup();
    renderWithApp(<SignInPage />);

    await user.type(await screen.findByLabelText("Email address"), "maya@example.edu");
    await user.click(screen.getByRole("button", { name: "Send sign-in code" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many code requests. Try again in 5 minutes.");
  });
});

describe("AskPage", () => {
  const answer: Answer = {
    answer: "The midterm is on October 15. [1]",
    found: true,
    cached: false,
    citations: [
      { number: 1, chunk_id: 9, document_id: "d1", course_name: "CS 2210", filename: "cs.pdf", page: 3, quote: "The midterm exam is on October 15" },
    ],
  };

  it("renders citation markers as buttons naming the course and page", () => {
    const onOpen = vi.fn();
    render(<AnswerView answer={answer} onOpen={onOpen} />);
    const marker = screen.getByRole("button", { name: "Source 1: CS 2210, page 3" });
    marker.click();
    expect(onOpen).toHaveBeenCalledWith({ documentId: "d1", page: 3, quote: "The midterm exam is on October 15", label: "CS 2210, page 3" });
    expect(screen.getByRole("button", { name: "[1] CS 2210, page 3" })).toBeInTheDocument();
  });

  it("shows not-found answers clearly", () => {
    render(<AnswerView answer={{ answer: "Not found in your documents.", found: false, citations: [], cached: false }} onOpen={vi.fn()} />);
    expect(screen.getByText(/Not found\./)).toBeInTheDocument();
  });

  it("shows the hourly limit with the wait time from Retry-After", async () => {
    mockApi({
      "/auth/refresh": () => json({ access_token: "tok", expires_in: 900 }),
      "/documents": () => json({ items: [], next_cursor: null }),
      "/ask": () => json({ detail: "Too many requests." }, 429, { "Retry-After": "720" }),
    });
    const user = userEvent.setup();
    renderWithApp(<AskPage />);

    await user.type(screen.getByLabelText("Your question"), "When is the midterm?");
    await user.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "You've hit the hourly question limit. Try again in 12 minutes.",
    );
  });
});
