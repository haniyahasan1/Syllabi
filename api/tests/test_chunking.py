"""Chunking: ~500-token pieces with 50-token overlap, one pass, never crossing a page."""

from app.ingestion.chunking import TOKEN_RE, chunk_pages, clean_text


def words(n: int, prefix: str = "w") -> str:
    return " ".join(f"{prefix}{i}" for i in range(n))


def test_short_page_becomes_one_chunk() -> None:
    chunks = chunk_pages(["The midterm is on October 15."])
    assert len(chunks) == 1
    assert chunks[0].page == 1 and chunks[0].index == 0
    assert chunks[0].text == "The midterm is on October 15."


def test_long_page_is_split_with_overlap() -> None:
    chunks = chunk_pages([words(1200)], max_tokens=500, overlap=50)
    assert [c.token_count for c in chunks] == [500, 500, 300]
    # Each chunk starts 450 tokens after the previous one, so 50 tokens are shared.
    first, second = chunks[0].text.split(), chunks[1].text.split()
    assert first[-50:] == second[:50]
    assert second[0] == "w450"


def test_chunks_never_cross_pages_and_keep_page_numbers() -> None:
    chunks = chunk_pages([words(10, "a"), "", words(600, "c")])
    assert [c.page for c in chunks] == [1, 3, 3]  # blank page 2 produces nothing
    assert [c.index for c in chunks] == [0, 1, 2]  # indexes stay sequential across pages
    assert all(c.text.startswith("c") for c in chunks[1:])


def test_chunk_text_is_an_exact_slice_of_the_page() -> None:
    page = "Final exam: Dec 12, 2027 (40%).   Bring ID!"
    chunk = chunk_pages([page])[0]
    assert chunk.text in clean_text(page)
    assert chunk.text.endswith("ID!")


def test_clean_text_strips_nul_and_collapses_whitespace() -> None:
    # Postgres text columns can't store NUL bytes; PDFs sometimes contain them.
    assert clean_text("Mid\x00term\n\n  exam\t") == "Mid term exam"


def test_tokens_count_words_and_punctuation() -> None:
    assert TOKEN_RE.findall("Due: Oct 15, 11:59pm.") == [
        "Due", ":", "Oct", "15", ",", "11", ":", "59pm", ".",
    ]  # fmt: skip


def test_output_size_is_linear_in_input() -> None:
    # With overlap 50 < 500, each token lands in at most 2 chunks: total output is O(n).
    for n in (1_000, 10_000, 50_000):
        chunks = chunk_pages([words(n)])
        assert sum(c.token_count for c in chunks) <= 2 * n
