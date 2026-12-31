"""kho RAG nghien cuu / mo phong: research_rag_collections, research_rag_chunks

Revision ID: c4e1a7d2b9f3
Revises: b7c2e91d4a10
Create Date: 2026-09-30 00:00:00

Migration 1 đọc db/schema.sql lúc chạy, nên DB tạo mới đã có sẵn hai bảng này; mọi bước
idempotent (IF NOT EXISTS) để DB mới và DB cũ cùng về một schema. Nguồn DDL: ARCHITECTURE.md §4.3.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c4e1a7d2b9f3"
down_revision: str | Sequence[str] | None = "b7c2e91d4a10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS research_rag_collections (
    namespace       text NOT NULL CHECK (namespace IN ('research','simulation')),
    collection      text NOT NULL,
    fingerprint     text NOT NULL,
    embedding_model text NOT NULL,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (namespace, collection)
);
CREATE TABLE IF NOT EXISTS research_rag_chunks (
    namespace       text NOT NULL,
    collection      text NOT NULL,
    chunk_id        text NOT NULL,
    record_id       text NOT NULL,
    content         text NOT NULL,
    metadata        jsonb NOT NULL,
    embedding_model text NOT NULL,
    embedding       vector NOT NULL,
    search_text     text NOT NULL,
    search_vector   tsvector GENERATED ALWAYS AS (to_tsvector('simple', search_text)) STORED,
    PRIMARY KEY (namespace, collection, chunk_id),
    FOREIGN KEY (namespace, collection) REFERENCES research_rag_collections(namespace, collection)
);
CREATE INDEX IF NOT EXISTS research_rag_lexical_idx ON research_rag_chunks USING gin (search_vector);
CREATE INDEX IF NOT EXISTS research_rag_metadata_idx ON research_rag_chunks USING gin (metadata);
"""

DOWNGRADE = """
DROP TABLE IF EXISTS research_rag_chunks;
DROP TABLE IF EXISTS research_rag_collections;
"""


def upgrade() -> None:
    op.get_bind().exec_driver_sql(UPGRADE)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE)
