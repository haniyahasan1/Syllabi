"""The heart of /ask, shared by the endpoint and the evaluation suite (evals/), so the
eval scores exactly the code students use.

Raises EmbeddingError or AnswerUnavailable; the caller decides how to report them.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.ask.answerer import Answerer, ModelAnswer
from app.ask.citations import GroundedAnswer, ground
from app.ask.retrieval import retrieve
from app.embeddings import Embedder


@dataclass(frozen=True, slots=True)
class PipelineResult:
    answer: GroundedAnswer
    sources: int  # chunks retrieved (for logs)


def answer_question(
    db: Session,
    user_id: uuid.UUID,
    question: str,
    course: str | None,
    *,
    embedder: Embedder,
    answerer: Answerer,
) -> PipelineResult:
    # Embed once, then one HNSW index search for the top 5 chunks.
    query_vector = embedder.embed_query(question)
    sources = retrieve(db, user_id, query_vector, course=course)
    # End the transaction now, so the pooled DB connection isn't held during the model call.
    db.commit()
    # Claude sees only those chunks and the question; then every citation is validated.
    result = answerer.answer(question, sources) if sources else ModelAnswer([])
    return PipelineResult(answer=ground(result, sources), sources=len(sources))
