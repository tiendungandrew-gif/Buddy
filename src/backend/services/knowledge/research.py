"""Ingest and retrieve for the research/simulation RAG store.

DB orchestration only. Chunking lives in `pipeline.chunk`, embeddings in
`pipeline.embed`. Never writes operational policy tables or authorizes an action.
Callers supply organization, audience and scope from a trusted selection or an
authenticated profile — never from user text or LLM output. SQL lives in
repositories/research_rag.py.
"""

import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.db import unit_of_work
from backend.repositories import research_rag as repo
from backend.services.pipeline.chunk import NAMESPACES, digest, lexical
from backend.services.pipeline.embed import (
    DEFAULT_CACHE,
    MIN_SIMILARITY,
    WARNING,
    default_model,
    dimensions,
    embed_cached,
    provider,
    validate_vector,
)


def validate_collection(namespace: str, collection: str) -> None:
    if namespace not in NAMESPACES or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", collection):
        raise ValueError("Invalid namespace or collection")


async def ingest(
    session: AsyncSession, prepared: dict, collection: str, model: str, cache: Path = DEFAULT_CACHE, embedder=None
) -> dict:
    """Replace one collection with a full snapshot, atomically and under an advisory lock.

    An unchanged snapshot makes no embedding call. Any failure leaves the previous snapshot intact.
    """
    namespace = prepared["namespace"]
    validate_collection(namespace, collection)
    fingerprint = digest([prepared, model, dimensions(model)])
    async with unit_of_work(session):
        await repo.lock_collection(session, namespace, collection)
        if await repo.collection_fingerprint(session, namespace, collection) == fingerprint:
            return dict(status="unchanged", chunks=len(prepared["chunks"]), fingerprint=fingerprint)
        vectors = await embed_cached([c["embedding_text"] for c in prepared["chunks"]], model, cache, embedder)
        await repo.replace_collection(
            session,
            namespace=namespace,
            collection=collection,
            fingerprint=fingerprint,
            model=model,
            chunks=[
                {**c, "embedding": vector, "search_text": lexical(c["embedding_text"])}
                for c, vector in zip(prepared["chunks"], vectors, strict=True)
            ],
        )
    return dict(status="indexed", chunks=len(vectors), excluded=prepared["excluded"], fingerprint=fingerprint)


def _unicase(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


async def retrieve(
    session: AsyncSession,
    query: str,
    *,
    namespace: str,
    collection: str,
    organization: str,
    audience: str,
    profile: dict | None = None,
    source_id: str | None = None,
    topic_keys: list[str] | None = None,
    as_of: date | None = None,
    top_k: int = 5,
    min_similarity: float | None = None,  # None = the floor that fits the model's score scale
    model: str | None = None,
    embedder=None,
) -> dict[str, Any]:
    """Evidence chunks with citations. `rrf_score` is a rank, not a probability of being right."""
    validate_collection(namespace, collection)
    if not query.strip() or not organization or not audience or not 1 <= top_k <= 20:
        raise ValueError("Query, organization, audience and top_k (1..20) are required")
    if len(query) > 8000 or not (min_similarity is None or -1 <= min_similarity <= 1):
        raise ValueError("Invalid query length or similarity threshold")
    profile = profile or {}
    if any(not isinstance(v, list) or not all(isinstance(x, str) for x in v) for v in profile.values()):
        raise ValueError("Profile scope values must be string lists")
    model = model or default_model()
    if min_similarity is None:
        min_similarity = MIN_SIMILARITY
    if await repo.collection_model(session, namespace, collection) != model:
        raise ValueError("Collection missing or embedding model mismatch; re-index before querying")
    vector = validate_vector(await (embedder or provider(model)).aembed_query(query), dimensions(model))
    rows = await repo.search(
        session,
        namespace=namespace,
        collection=collection,
        model=model,
        embedding=json.dumps(vector),
        organization=organization,
        audience=audience,
        profile=json.dumps(profile),
        source_id=source_id,
        topic_keys=topic_keys,
        as_of=(as_of or date.today()).isoformat(),
        query=lexical(query),
        min_similarity=min_similarity,
        candidate_limit=min(40, top_k * 4),
    )
    chunks, seen = [], set()
    for item in rows:
        signature = " ".join(_unicase(item["content"]).split())
        if signature in seen:
            continue
        seen.add(signature)
        item["rrf_score"] = float(item["rrf_score"])
        meta = item["metadata"]
        item["citation"] = {
            key: meta.get(key)
            for key in (
                "document_id",
                "title",
                "section",
                "source_id",
                "source_uri",
                "pdf_pages",
                "version",
                "effective_from",
                "effective_to",
                "organization",
                "content_kind",
                "synthetic",
                "topic_key",
            )
        }
        item["citation"]["chunk_id"] = item["chunk_id"]
        chunks.append(item)
        if len(chunks) == top_k:
            break
    return dict(
        status="retrieved" if chunks else "insufficient_evidence",
        namespace=namespace,
        collection=collection,
        retrieved_chunks=chunks,
        operational_enabled=False,
        execution_authorization=False,
        warning=WARNING,
    )
