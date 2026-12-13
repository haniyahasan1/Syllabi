"""Split page text into overlapping chunks in a single pass.

Design choice: chunks never cross a page boundary. A citation then points at exactly one
page, which is what students check against. The cost is a few short chunks at page ends.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

# Approximate tokens: words and individual punctuation marks. Close enough to the
# embedding model's own tokenizer for sizing chunks, with no extra dependency.
TOKEN_RE = re.compile(r"\w+|[^\w\s]")


@dataclass(frozen=True, slots=True)
class TextChunk:
    index: int  # position in the whole document (0, 1, 2, ...)
    page: int  # 1-based page number
    text: str
    token_count: int


def clean_text(raw: str) -> str:
    """Drop NUL bytes (Postgres text can't store them) and collapse runs of whitespace. O(n)."""
    return " ".join(raw.replace("\x00", " ").split())


def chunk_pages(pages: Sequence[str], max_tokens: int = 500, overlap: int = 50) -> list[TextChunk]:
    """Windows of up to `max_tokens` tokens, each starting `max_tokens - overlap` after the last.

    O(n) in the total text: each page is tokenised once, and since overlap < max_tokens / 2,
    every token is copied into at most 2 chunks.
    """
    step = max_tokens - overlap
    chunks: list[TextChunk] = []
    for page_number, raw in enumerate(pages, start=1):
        text = clean_text(raw)
        # Keep each token's (start, end) offsets, so chunk text is an exact slice of the
        # page: the original spacing and punctuation survive for citation highlighting.
        spans = [m.span() for m in TOKEN_RE.finditer(text)]
        start = 0
        while start < len(spans):
            end = min(start + max_tokens, len(spans))
            chunks.append(
                TextChunk(
                    index=len(chunks),
                    page=page_number,
                    text=text[spans[start][0] : spans[end - 1][1]],
                    token_count=end - start,
                )
            )
            if end == len(spans):
                break
            start += step
    return chunks
