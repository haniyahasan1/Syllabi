"""Vector search over one user's chunks. Shared by /ask now and the MCP server later."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Chunk, Document

TOP_K = 5


@dataclass(frozen=True, slots=True)
class Source:
    """One retrieved chunk plus what a citation needs to point at it."""

    chunk_id: int
    document_id: uuid.UUID
    course_name: str
    filename: str
    page: int
    text: str
    distance: float  # cosine distance: 0 = same direction, lower is more relevant


def retrieve(
    db: Session,
    user_id: uuid.UUID,
    query_vector: list[float],
    *,
    course: str | None = None,
    k: int = TOP_K,
) -> list[Source]:
    """The user's k chunks closest to the query, best first.

    One query, ordered by `<=>` so Postgres walks the HNSW index: roughly O(log n) per
    search rather than scoring every chunk. The explicit user_id filter is the first guard;
    row-level security on the session is the second.
    """
    # The user/course filter is applied while walking the index. With strict ordering off,
    # pgvector keeps scanning until it has k matching rows, so a filter can't starve results
    # (plain HNSW stops after ef_search candidates and might return fewer than k).
    db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))

    distance = Chunk.embedding.cosine_distance(query_vector)
    stmt = (
        select(
            Chunk.id,
            Chunk.document_id,
            Document.course_name,
            Document.filename,
            Chunk.page,
            Chunk.text,
            distance.label("distance"),
        )
        # Primary-key lookup per hit (k = 5), on the same composite key the FK enforces.
        .join(Document, (Document.id == Chunk.document_id) & (Document.user_id == Chunk.user_id))
        .where(Chunk.user_id == user_id, Document.status == "ready")
        .order_by(distance)
        .limit(k)
    )
    if course is not None:
        stmt = stmt.where(Document.course_name == course)

    rows = db.execute(stmt).all()
    # relaxed_order can return near-ties slightly out of order; re-sorting 5 rows is O(1).
    sources = [Source(r[0], r[1], r[2], r[3], r[4], r[5], float(r[6])) for r in rows]
    return sorted(sources, key=lambda s: s.distance)
