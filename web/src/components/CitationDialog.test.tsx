import { render, screen } from "@testing-library/react";
import { CitationDialog } from "./CitationDialog";

// Stand in for pdf.js failing to start, as it did on Safari 17 ("Can't find variable: Iterator").
vi.mock("./PdfViewer", () => ({
  default: () => {
    throw new ReferenceError("Can't find variable: Iterator");
  },
}));

vi.mock("../api/hooks", () => ({
  fetchPdfUrl: vi.fn(async () => "https://files.example/syllabus.pdf"),
}));

const target = { documentId: "d1", page: 2, quote: "Midterm", label: "Source 1" };

test("a viewer crash shows a fallback link instead of breaking the page", async () => {
  // React logs caught render errors to the console; keep the test output clean.
  vi.spyOn(console, "error").mockImplementation(() => {});
  render(<CitationDialog target={target} onClose={() => {}} />);

  expect(await screen.findByText(/can't show this PDF here/i)).toBeInTheDocument();
  // jsdom has no showModal(), so the dialog counts as hidden; "hidden: true" looks inside anyway.
  const link = await screen.findByRole("link", { name: /open the pdf/i, hidden: true });
  expect(link).toHaveAttribute("href", "https://files.example/syllabus.pdf#page=2");
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", "noopener noreferrer");
  // The dialog itself is still there, so the student can close it and carry on.
  expect(screen.getByRole("button", { name: "Close", hidden: true })).toBeInTheDocument();
});
