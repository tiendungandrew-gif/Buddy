"""Chẩn đoán vì sao một câu hỏi rơi về fallback: in similarity top-k, scope, version.

Dùng: .venv/bin/python -m scripts.diagnose_retrieval "Nội quy là gì?" --employee <uuid>
Không có employee thì chỉ chạy rewrite + lexical-score offline (không cần DB).
"""

import argparse
import asyncio
import sys
from uuid import UUID

sys.path.insert(0, "src")


async def offline(query: str) -> None:
    from backend.services.knowledge.rerank import lexical_score
    from backend.services.knowledge.rewrite import manual_variants, rewrite_query, search_texts

    try:
        rewrite = await rewrite_query(query)
    except Exception as exc:  # LLM down vẫn chẩn đoán được bằng biến thể thủ công
        print(f"rewrite LLM lỗi ({exc}), dùng biến thể thủ công")
        rewrite = None
    texts = search_texts(query, rewrite)
    print(f"query: {query}")
    print(f"variants ({len(texts)}):")
    for t in texts:
        print(f"  - {t}")
    print(f"keywords: {(rewrite.keywords if rewrite else [])}")
    print(f"manual: {manual_variants(query)}")
    print(f"lexical self-score: {lexical_score(query, (rewrite.keywords if rewrite else []), query):.3f}")


async def online(query: str, employee_id: str) -> None:
    from backend.config import get_settings
    from backend.db import async_session
    from backend.repositories.knowledge import retrieve_lexical_for_employee, retrieve_top_chunks
    from backend.services.knowledge.rerank import rerank_chunks, rrf_fuse
    from backend.services.knowledge.rewrite import rewrite_query, search_texts
    from backend.services.knowledge.research import provider

    settings = get_settings()
    rewrite = await rewrite_query(query)
    texts = search_texts(query, rewrite)
    print(f"model: {settings.operational_embedding_name}")
    print(f"threshold={settings.rag_similarity_threshold}")
    print(f"variants: {texts}")
    print(f"keywords: {rewrite.keywords}")
    embedder = provider(settings.operational_embedding_name)
    ranked = []
    # Gom batch embed 1 call thay vì lặp từng request riêng
    if hasattr(embedder, "aembed_documents"):
        try:
            vectors = await embedder.aembed_documents(texts)
        except Exception:
            vectors = [await embedder.aembed_query(t) for t in texts]
    else:
        vectors = [await embedder.aembed_query(t) for t in texts]

    async with async_session() as session:
        for text, vec in zip(texts, vectors):
            batch = await retrieve_top_chunks(session, UUID(employee_id), vec, top_k=settings.retrieval_candidate_k)
            print(f"  variant {text[:60]!r}: {len(batch)} candidates")
            for c in batch[:5]:
                print(f"    sim={c.get('similarity'):.3f} doc={c.get('title')[:50]} chunk={c.get('chunk_id')}")
            if batch:
                ranked.append(batch)
        try:
            lex = await retrieve_lexical_for_employee(session, UUID(employee_id), rewrite.keywords, top_k=10)
            print(f"  lexical: {len(lex)} candidates")
            for c in lex[:5]:
                print(f"    hit={c.get('similarity'):.3f} doc={c.get('title')[:50]}")
            if lex:
                ranked.append(lex)
        except Exception as exc:
            print(f"  lexical lỗi: {exc}")
    fused = rrf_fuse(ranked) if ranked else []
    reranked = rerank_chunks(fused, query=query, keywords=rewrite.keywords)[:5]
    print("fused+rerank top-5:")
    for c in reranked:
        print(
            f"  combined={c.get('combined_score'):.3f} sim={c.get('similarity'):.3f} "
            f"lex={c.get('lexical_score'):.3f} doc={c.get('title')[:50]} scope_doc={c.get('topic_key')}"
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("query")
    parser.add_argument("--employee", default=None)
    args = parser.parse_args()
    if args.employee:
        asyncio.run(online(args.query, args.employee))
    else:
        asyncio.run(offline(args.query))


if __name__ == "__main__":
    main()
