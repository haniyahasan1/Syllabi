-- Runs once, the first time the Postgres volume is created.
-- Enables pgvector so Milestone 1's migrations can create vector(1024) columns and HNSW indexes.
CREATE EXTENSION IF NOT EXISTS vector;
