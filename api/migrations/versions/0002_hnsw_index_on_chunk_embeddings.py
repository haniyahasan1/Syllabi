"""HNSW index on chunk embeddings, for fast nearest-neighbour search (/ask, Milestone 3)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12 19:54:06.833167

HNSW builds a layered graph over the vectors. A search walks the graph in roughly O(log n)
hops instead of computing the distance to every chunk. Default build settings (m=16,
ef_construction=64) suit a table of this size. On a large live table this would be created
with CREATE INDEX CONCURRENTLY; here the table is new and small.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_chunks_embedding_hnsw",
        "chunks",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},  # cosine: Voyage vectors are normalised
    )


def downgrade() -> None:
    op.drop_index("ix_chunks_embedding_hnsw", table_name="chunks")
