"""Mô phỏng chat trên .chunks.json: bộ nhớ thay DB phải được graph thật gọi đúng chỗ."""

from types import SimpleNamespace

import numpy as np
import pytest

CHUNKS = [
    {"ord": 0, "section": "Ca trực", "pages": "tr. 2", "content": "Điều dưỡng mới không làm ca đêm một mình trong 03 tháng đầu.",
     "source": "v03.pdf", "title": "Lộ trình hội nhập"},
    {"ord": 1, "section": "Phân loại", "pages": "tr. 3", "content": "Mức 4 có thể nặng lên: 60 phút.",
     "source": "v03.pdf", "title": "Lộ trình hội nhập"},
]


@pytest.fixture
def store():
    from scripts.chat_sim import MemoryStore, as_rows

    return MemoryStore(as_rows(CHUNKS), np.array([[1.0, 0.0], [0.0, 1.0]]))


@pytest.mark.asyncio
async def test_rows_look_like_doc_chunks_and_lexical_scores_like_ilike(store):
    assert store.rows[0]["heading"] == "Ca trực · tr. 2" and store.rows[0]["chunk_id"] == 1
    hits = await store.lexical(None, None, ["CA ĐÊM", "nhân viên", "ca đêm"])  # không phân biệt hoa thường
    assert [h["chunk_id"] for h in hits] == [1] and hits[0]["similarity"] == pytest.approx(2 / 3)
    ranked = await store.vector(None, None, [0.1, 0.9], top_k=1)
    assert [r["chunk_id"] for r in ranked] == [2] and ranked[0]["similarity"] == pytest.approx(0.9939, abs=1e-3)


@pytest.mark.asyncio
async def test_real_graph_answers_from_memory_store_with_citation(monkeypatch, store):
    from scripts.chat_sim import install

    from backend.agents import graph
    from backend.agents.nodes import grounding
    from backend.services.knowledge import rewrite

    async def no_rewrite(query):
        return None

    class Draft:
        async def ainvoke(self, messages):
            return grounding.ChatDraft(kind="grounded", answer="Không, 3 tháng đầu chưa trực đêm một mình.",
                                       source_chunk_ids=[1])

    monkeypatch.setattr(rewrite, "rewrite_query", no_rewrite)
    monkeypatch.setattr(grounding, "provider", lambda model: SimpleNamespace(
        aembed_documents=lambda texts: _vectors(len(texts)), aembed_query=lambda text: _one()))
    monkeypatch.setattr(grounding, "structured", lambda llm, schema: Draft())
    monkeypatch.setattr(grounding, "get_llm", lambda *a, **k: None)
    monkeypatch.setattr(grounding.get_settings(), "rag_similarity_threshold", 0.5)
    for name in ("retrieve_top_chunks", "record_prompt_injection", "list_checklist"):
        monkeypatch.setattr(grounding, name, getattr(grounding, name))  # install() ghi đè — trả lại sau test
    from backend.repositories import knowledge
    from backend.services.knowledge import rerank

    monkeypatch.setattr(knowledge, "retrieve_lexical_for_employee", knowledge.retrieve_lexical_for_employee)
    monkeypatch.setattr(rerank, "rerank_chunks", rerank.rerank_chunks)
    install(store)
    result = await graph.agent.ainvoke(
        {"query": "Điều dưỡng mới có trực đêm một mình không?", "employee_id": "00000000-0000-0000-0000-000000000001",
         "user_id": "00000000-0000-0000-0000-000000000002"},
        config={"configurable": {"db_session": None}},
    )
    assert result["answer_status"] == "answered"
    assert [c["section"] for c in result["citations"]] == ["Ca trực · tr. 2"]
    assert store.trace["vector_calls"] >= 1 and store.trace["reranked"][0]["chunk_id"] == 1


async def _vectors(n):
    return [[1.0, 0.0]] * n


async def _one():
    return [1.0, 0.0]
