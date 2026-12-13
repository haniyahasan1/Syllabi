"""Offline stand-ins for Claude, for local development without a key and for the
end-to-end browser test (AI_BACKEND=fake). Refused in production by config validation.

They follow the same contracts as the real models, so everything downstream (citation
checks, tool-call validation, saving) runs exactly as it does with Claude.
"""

import re
from collections.abc import Sequence

from app.ask.answerer import NOT_FOUND_MARKER, AnswerSegment, ModelAnswer, RawCitation
from app.ask.retrieval import Source
from app.extraction.agent import DocChunk, ExtractionContext, Handler, RunReport

_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset({
    "a", "an", "and", "are", "at", "do", "does", "for", "from", "how", "in", "is", "it",
    "much", "my", "of", "on", "the", "to", "was", "what", "when", "where", "which", "who",
    "why", "will",
})  # fmt: skip
_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
_DATE = re.compile(rf"\b({'|'.join(_MONTHS)}) (\d{{1,2}}), (\d{{4}})\b")
# Words between an item's name and its date, e.g. "Assignment 1 is due on <date>".
_LEAD_IN = re.compile(r"(\s+(is|are|was|will|be|held|due|on|by|written|takes|place))+\s*$")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower())) - _STOP


class FakeAnswerer:
    """Quotes the retrieved sentence sharing the most words with the question.

    O(total source text). Two or more shared content words count as an answer.
    """

    def answer(self, question: str, sources: Sequence[Source]) -> ModelAnswer:
        wanted = _words(question)
        best: tuple[int, int, str] = (0, -1, "")
        for index, source in enumerate(sources):
            for sentence in _SENTENCE.split(source.text):
                overlap = len(wanted & _words(sentence))
                if overlap > best[0]:
                    best = (overlap, index, sentence.strip())
        overlap, index, sentence = best
        if overlap < 2:
            return ModelAnswer(segments=[AnswerSegment(NOT_FOUND_MARKER, [])])
        return ModelAnswer(segments=[AnswerSegment(sentence, [RawCitation(index, sentence)])])


class FakeExtractor:
    """Saves every sentence containing a full date ("March 3, 2027"). O(total text)."""

    def run(
        self, chunks: Sequence[DocChunk], context: ExtractionContext, handle: Handler
    ) -> RunReport:
        calls = 0
        for chunk in chunks:
            for sentence in _SENTENCE.split(chunk.text):
                match = _DATE.search(sentence)
                if match is None:
                    continue
                title = _LEAD_IN.sub("", sentence[: match.start()]).strip(" ,.:;-")
                if not title:
                    continue
                month = _MONTHS.index(match.group(1)) + 1
                calls += 1
                handle(
                    {
                        "title": title[:120],
                        "due_date": f"{match.group(3)}-{month:02d}-{int(match.group(2)):02d}",
                        "weight_percent": None,
                        "page": chunk.page,
                        "confidence": 0.9,
                    }
                )
        return RunReport(turns=1, tool_calls=calls, refused=False)
