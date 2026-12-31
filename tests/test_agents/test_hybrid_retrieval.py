"""Hồi quy cho fix fallback oan: rewrite + RRF + rerank từ vựng."""

import pytest

from backend.services.knowledge.rerank import lexical_score, rerank_chunks, rrf_fuse
from backend.services.knowledge.rewrite import manual_variants, search_texts


def test_manual_variants_cover_nodiacritics_and_synonym():
    variants = manual_variants("Doc noi quy co tu xac nhan duoc khong?")
    assert variants and variants[0].startswith("Doc noi quy")
    assert any("quy định" in v or "quy dinh" in v.lower() or "nội quy" in v for v in manual_variants("Nội quy là gì?"))


def test_search_texts_dedups_and_caps():
    texts = search_texts("Nội quy là gì? Thủ tục ra sao?", None)
    assert 1 <= len(texts) <= 4
    assert texts[0] == "Nội quy là gì? Thủ tục ra sao?"


def test_rrf_fuse_keeps_best_similarity_and_orders_by_rrf():
    a = {"document_id": "d1", "chunk_id": 1, "similarity": 0.31, "content": "x", "title": "Nội quy"}
    b = {"document_id": "d2", "chunk_id": 2, "similarity": 0.90, "content": "y", "title": "Khác"}
    fused = rrf_fuse([[a], [b, a]])
    assert { (c["document_id"], c["chunk_id"]) for c in fused } == {("d1", 1), ("d2", 2)}
    # d1 xuất hiện 2 bảng nên RRF cao hơn dù cosine thấp hơn.
    assert (fused[0]["document_id"], fused[0]["chunk_id"]) == ("d1", 1)
    assert fused[0]["similarity"] == 0.31


def test_lexical_score_rescues_synonym_and_nodiacritics():
    content = "Quy định về nghỉ hàng năm của nhân viên mới."
    assert lexical_score("Nghỉ phép năm cần thủ tục gì?", ["nghỉ", "phép", "năm"], content) > 0
    assert lexical_score("Doc noi quy co tu xac nhan?", ["noi", "quy"], "Nội quy có tự xác nhận được.") > 0
    assert lexical_score("", [], content) == 0.0


def test_rerank_puts_lexical_match_first_despite_lower_cosine():
    low_but_exact = {
        "document_id": "d1", "chunk_id": 1, "similarity": 0.31,
        "title": "Nội quy", "content": "Nội quy có tự xác nhận được không? Xem quy định.",
    }
    high_but_off = {
        "document_id": "d2", "chunk_id": 2, "similarity": 0.45,
        "title": "Khác", "content": "Lịch trực và phân công hoàn toàn khác.",
    }
    ranked = rerank_chunks(
        [high_but_off, low_but_exact], query="Nội quy là gì?", keywords=["nội", "quy"]
    )
    assert ranked[0]["chunk_id"] == 1
    assert ranked[0]["combined_score"] > ranked[1]["combined_score"]


@pytest.mark.asyncio
async def test_retrieve_uses_top3_after_rerank_not_single_best(monkeypatch):
    """Top-1 nhiễu thấp nhưng top-2 trúng sau rerank thì không được fallback."""
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from backend.agents.nodes import grounding

    async def fake_rewrite(query):
        from backend.services.knowledge.rewrite import QueryRewrite

        return QueryRewrite(normalized=query, variants=[query], keywords=["nội", "quy"])

    import backend.services.knowledge.rewrite as query_rewrite

    monkeypatch.setattr(query_rewrite, "rewrite_query", fake_rewrite)
    monkeypatch.setattr(query_rewrite, "search_texts", lambda q, r: [q])

    from types import SimpleNamespace

    fake_settings = SimpleNamespace(
        operational_embedding_name="text-embedding-3-small",
        rag_similarity_threshold=0.72,
        retrieval_top_k=5,
        retrieval_candidate_k=20,
        query_rewrite_enabled=True,
        lexical_rerank_enabled=True,
    )
    monkeypatch.setattr(grounding, "get_settings", lambda: fake_settings)
    monkeypatch.setattr(
        grounding, "provider", lambda _name: SimpleNamespace(aembed_query=AsyncMock(return_value=[0.0]))
    )

    good = dict(
        document_id=str(uuid4()), chunk_id=7, title="Nội quy", heading="Nội quy",
        ord=0, effective_date="2026-01-01", version="1", content="Nội quy của nhân viên mới.",
        similarity=0.80, topic_state="ok", volatility="low",
        contact_name=None, contact_phone=None, has_upload=False, source_uri=None,
    )
    noisy = dict(good, chunk_id=8, content="Chuyện hoàn toàn khác.", similarity=0.60)
    monkeypatch.setattr(grounding, "retrieve_top_chunks", AsyncMock(return_value=[noisy, good]))

    async def fake_lex(*a, **k):
        return []

    monkeypatch.setattr(grounding, "retrieve_lexical_for_employee", fake_lex, raising=False)
    import backend.repositories.knowledge as knowledge

    monkeypatch.setattr(knowledge, "retrieve_lexical_for_employee", fake_lex, raising=True)

    state = {
        "query": "Nội quy là gì?", "employee_id": str(uuid4()), "user_id": str(uuid4()),
        "intent": "business",
    }
    config = {"configurable": {"db_session": object()}}
    result = await grounding.retrieve_node(state, config)
    # Ứng viên nhiễu đứng đầu (0.60) không kéo cả lượt về fallback: xét top-3 sau rerank, chunk đúng
    # 0.80 vượt ngưỡng 0.72 của text-embedding-3-small → có chunk.
    assert result.get("answer_status") is None
    assert result["retrieved_chunks"], "phải giữ được chunk đúng thay vì fallback"
