import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { makeQueryClient } from "../App";
import type { Deadline, Doc } from "../api/types";
import { AuthProvider } from "../auth/AuthProvider";
import { Layout } from "../components/Layout";
import { addDays, todayIso } from "../lib/calendar";
import { OverviewPage } from "./OverviewPage";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const today = todayIso();

function doc(id: string, course_name: string): Doc {
  return {
    id,
    course_name,
    filename: `${id}.pdf`,
    status: "ready",
    failure_reason: null,
    page_count: 6,
    extraction_status: "done",
    extraction_error: null,
    created_at: "2027-01-01T00:00:00Z",
  };
}

function deadline(id: string, title: string, offsetDays: number): Deadline {
  return {
    id,
    document_id: "d1",
    course_name: "PSYC 201",
    title,
    due_date: addDays(today, offsetDays),
    weight_percent: 25,
    page: 4,
    confidence: 0.9,
    status: "unconfirmed",
    needs_review: false,
  };
}

function mockApi(documents: Doc[], deadlines: Deadline[]) {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url.startsWith("/api/auth/refresh")) return json({ access_token: "tok", expires_in: 900 });
    if (url.startsWith("/api/auth/me")) return json({ id: "u1", email: "maya@example.edu" });
    if (url.startsWith("/api/documents")) return json({ items: documents, next_cursor: null });
    if (url.startsWith("/api/deadlines")) return json({ items: deadlines, next_cursor: null });
    return json({ detail: "not mocked" }, 404);
  });
}

function renderSignedIn() {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route element={<Layout />}>
              <Route index element={<OverviewPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("OverviewPage", () => {
  it("shows the syllabus count, the first three syllabi and the next three deadlines", async () => {
    mockApi(
      [doc("d1", "PSYC 201"), doc("d2", "STAT 110"), doc("d3", "HIST 240"), doc("d4", "BIO 100")],
      [
        deadline("past", "Old quiz", -3),
        deadline("e4", "Final exam", 30),
        deadline("e1", "Research quiz", 2),
        deadline("e3", "Midterm", 9),
        deadline("e2", "Problem set", 4),
      ],
    );
    renderSignedIn();

    expect(await screen.findByRole("heading", { name: /Your semester,\s*sorted\./ })).toBeInTheDocument();
    const syllabi = screen.getByRole("region", { name: /My syllabi/ });
    expect(await within(syllabi).findByText("PSYC 201")).toBeInTheDocument();
    expect(within(syllabi).getByText("4")).toBeInTheDocument(); // count badge
    expect(within(syllabi).queryByText("BIO 100")).not.toBeInTheDocument(); // only the first three

    const upcoming = screen.getByRole("region", { name: "Upcoming deadlines" });
    const titles = (await within(upcoming).findAllByRole("heading", { level: 3 })).map((h) => h.textContent);
    expect(titles).toEqual(["Research quiz", "Problem set", "Midterm"]);
    expect(within(upcoming).getByText("Next 7 days · 2 deadlines")).toBeInTheDocument();
  });

  it("invites a first upload when there is nothing yet", async () => {
    mockApi([], []);
    renderSignedIn();
    expect(await screen.findByText("No syllabi yet. Upload one to get started.")).toBeInTheDocument();
    expect(screen.getByText("No upcoming deadlines.")).toBeInTheDocument();
  });
});

describe("Layout", () => {
  it("links the five screens and shows the signed-in address, partly hidden", async () => {
    mockApi([], []);
    renderSignedIn();
    const nav = await screen.findByRole("navigation", { name: "Workspace" });
    const links = within(nav).getAllByRole("link").map((a) => a.textContent);
    expect(links).toEqual(["Overview", "My syllabi", "Ask Syllabi", "Calendar", "Settings"]);
    expect(await screen.findByText("m***@example.edu")).toBeInTheDocument();
    expect(screen.queryByText("maya@example.edu")).not.toBeInTheDocument();
  });

  it("opens the upload dialog from the top bar", async () => {
    mockApi([], []);
    const user = userEvent.setup();
    renderSignedIn();
    await user.click(await screen.findByRole("button", { name: "Upload syllabus" }));
    const dialog = screen.getByRole("dialog", { name: "Upload a syllabus" });
    expect(within(dialog).getByLabelText("Course name")).toBeInTheDocument();
  });
});
