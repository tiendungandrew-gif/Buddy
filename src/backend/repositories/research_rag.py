"""SQL for the research/simulation RAG store (tables research_rag_*; never documents/doc_chunks)."""

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Filter first (namespace, collection, model, organization, audience, scope, effective dates,
# optional source and topics), then rank: dense cosine and 'simple' full-text, fused by RRF.
SEARCH_SQL = """
WITH eligible AS MATERIALIZED (
    SELECT chunk_id, record_id, content, metadata, search_vector,
           (1 - (embedding <=> CAST(:embedding AS vector)))::float AS similarity
    FROM research_rag_chunks
    WHERE namespace = :namespace AND collection = :collection AND embedding_model = :model
      AND metadata->>'organization' = :organization
      AND (metadata->'audience') ? :audience
      AND NOT EXISTS (
          SELECT 1 FROM jsonb_each(COALESCE(metadata->'scope', '{}'::jsonb)) AS rule
          WHERE NOT EXISTS (
              SELECT 1 FROM jsonb_array_elements_text(rule.value) AS allowed(value)
              WHERE (CAST(:profile AS jsonb)->rule.key) ? allowed.value
          )
      )
      AND (CAST(:source_id AS text) IS NULL OR metadata->>'source_id' = :source_id)
      AND (CAST(:topic_keys AS text[]) IS NULL OR metadata->>'topic_key' = ANY(CAST(:topic_keys AS text[])))
      AND (:namespace = 'research' OR (
          (metadata->>'effective_from')::date <= CAST(:as_of AS date)
          AND (metadata->>'effective_to' IS NULL OR (metadata->>'effective_to')::date >= CAST(:as_of AS date))
      ))
), dense AS (
    SELECT *, row_number() OVER (ORDER BY similarity DESC, chunk_id) AS dense_rank
    FROM eligible WHERE similarity >= :min_similarity ORDER BY similarity DESC, chunk_id LIMIT 40
), sparse AS (
    SELECT *, row_number() OVER (
        ORDER BY ts_rank_cd(search_vector, plainto_tsquery('simple', :query)) DESC, chunk_id
    ) AS sparse_rank
    FROM eligible WHERE search_vector @@ plainto_tsquery('simple', :query)
    ORDER BY ts_rank_cd(search_vector, plainto_tsquery('simple', :query)) DESC, chunk_id LIMIT 40
)
SELECT COALESCE(d.chunk_id, s.chunk_id) AS chunk_id,
       COALESCE(d.record_id, s.record_id) AS record_id,
       COALESCE(d.content, s.content) AS content,
       COALESCE(d.metadata, s.metadata) AS metadata,
       COALESCE(d.similarity, s.similarity) AS similarity,
       COALESCE(1.0/(60+d.dense_rank), 0) + COALESCE(1.0/(60+s.sparse_rank), 0) AS rrf_score
FROM dense d FULL OUTER JOIN sparse s ON d.chunk_id = s.chunk_id
ORDER BY rrf_score DESC, similarity DESC, chunk_id LIMIT :candidate_limit
"""


async def lock_collection(session: AsyncSession, namespace: str, collection: str) -> None:
    """Serialize imports of one collection for the rest of the transaction."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"p145-rag:{namespace}:{collection}"}
    )


async def collection_fingerprint(session: AsyncSession, namespace: str, collection: str) -> str | None:
    result = await session.execute(
        text("SELECT fingerprint FROM research_rag_collections WHERE namespace = :n AND collection = :c"),
        {"n": namespace, "c": collection},
    )
    return result.scalar_one_or_none()


async def collection_model(session: AsyncSession, namespace: str, collection: str) -> str | None:
    result = await session.execute(
        text("SELECT embedding_model FROM research_rag_collections WHERE namespace = :n AND collection = :c"),
        {"n": namespace, "c": collection},
    )
    return result.scalar_one_or_none()


async def replace_collection(
    session: AsyncSession,
    *,
    namespace: str,
    collection: str,
    fingerprint: str,
    model: str,
    chunks: list[dict[str, Any]],
) -> None:
    """Upsert the collection row and replace every chunk. The caller owns the transaction."""
    key = {"namespace": namespace, "collection": collection}
    await session.execute(
        text(
            """
            INSERT INTO research_rag_collections (namespace, collection, fingerprint, embedding_model)
            VALUES (:namespace, :collection, :fingerprint, :model)
            ON CONFLICT (namespace, collection) DO UPDATE
            SET fingerprint = EXCLUDED.fingerprint, embedding_model = EXCLUDED.embedding_model, updated_at = now()
            """
        ),
        {**key, "fingerprint": fingerprint, "model": model},
    )
    await session.execute(
        text("DELETE FROM research_rag_chunks WHERE namespace = :namespace AND collection = :collection"), key
    )
    await session.execute(
        text(
            """
            INSERT INTO research_rag_chunks
                (namespace, collection, chunk_id, record_id, content, metadata, embedding_model, embedding, search_text)
            VALUES (:namespace, :collection, :chunk_id, :record_id, :content, CAST(:metadata AS jsonb),
                    :model, CAST(:embedding AS vector), :search_text)
            """
        ),
        [
            {
                **key,
                "chunk_id": c["chunk_id"],
                "record_id": c["record_id"],
                "content": c["content"],
                "metadata": json.dumps(c["metadata"], ensure_ascii=False),
                "model": model,
                "embedding": json.dumps(c["embedding"]),
                "search_text": c["search_text"],
            }
            for c in chunks
        ],
    )


async def search(session: AsyncSession, **params: Any) -> list[dict[str, Any]]:
    """Run SEARCH_SQL. `params` are the bind values named in the query."""
    result = await session.execute(text(SEARCH_SQL), params)
    return [dict(row) for row in result.mappings().all()]
