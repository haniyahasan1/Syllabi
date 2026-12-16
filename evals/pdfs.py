"""Turns a fictional syllabus into a real PDF. Shared by run.py and cluster.py."""

from fpdf import FPDF


def make_pdf(pages: tuple[str, ...]) -> bytes:
    """One PDF page per string; fails loudly if any text would spill onto an extra page,
    since expected page numbers depend on it."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_font("Helvetica", size=10)
    for page_text in pages:
        pdf.add_page()
        before = pdf.page_no()
        pdf.multi_cell(0, 5, page_text)
        if pdf.page_no() != before:
            raise ValueError("a syllabus page doesn't fit on one PDF page")
    return bytes(pdf.output())
