"""Generate test PDFs in memory. All content is fictional."""

from fpdf import FPDF


def make_pdf(pages: list[str]) -> bytes:
    """One PDF page per string. An empty string makes a blank page (no selectable text)."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=False)  # keep exactly one PDF page per input string
    pdf.set_font("Helvetica", size=7)
    for text in pages:
        pdf.add_page()
        if text:
            pdf.multi_cell(0, 3, text)
    return bytes(pdf.output())


_TOPICS = [
    "recursion and the call stack",
    "linked lists and amortised analysis",
    "hash tables and collision handling",
    "binary search trees and balancing",
    "graph traversal with BFS and DFS",
    "shortest paths with Dijkstra's algorithm",
]


def syllabus_page(page_no: int) -> str:
    """About 300 words of syllabus-like text, with a dated deadline on every page."""
    topic = _TOPICS[page_no % len(_TOPICS)]
    week = page_no + 1
    filler = (
        f"In week {week} we study {topic}. Lectures cover the core ideas, worked examples, "
        "and common mistakes. Tutorials give practice problems that build toward the "
        "assignments. Read the assigned chapter before class and bring questions. "
    )
    deadline = (
        f"Assignment {week} is due on October {week:02d}, 2027 at 11:59 pm and is worth 5% "
        "of the final grade. Late submissions lose 10% per day. "
    )
    return f"CS 2210 Data Structures - Week {week}. " + deadline + filler * 6


def sample_syllabus(pages: int) -> bytes:
    return make_pdf([syllabus_page(i) for i in range(pages)])
