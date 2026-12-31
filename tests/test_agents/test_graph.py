import pytest
from langgraph.checkpoint.memory import InMemorySaver

from backend.agents import graph
from backend.agents.nodes import grounding

agent = graph.agent


@pytest.mark.asyncio
async def test_agent_basic_flow():
    result = await agent.ainvoke({"query": "Hello"})
    assert "response" in result


@pytest.mark.asyncio
async def test_agent_state_structure():
    result = await agent.ainvoke({"query": "Test query"})
    assert isinstance(result, dict)
    assert "query" in result


@pytest.mark.asyncio
async def test_checkpoint_does_not_reuse_previous_answer(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    # LLM không khả dụng, không căn cứ → từ khoá chọn giữa từ chối và chuyển HR.
    monkeypatch.setattr(grounding, "get_llm", lambda: (_ for _ in ()).throw(RuntimeError("no llm")))
    settings = SimpleNamespace(
        operational_embedding_name="test",
        rag_similarity_threshold=0.72, rag_out_of_scope_threshold=0.45,
    )
    embeddings = SimpleNamespace(aembed_query=AsyncMock(return_value=[0.0]))
    retrieve = AsyncMock(return_value=[{"similarity": 0.6}])
    monkeypatch.setattr(grounding, "get_settings", lambda: settings)
    monkeypatch.setattr(grounding, "provider", lambda _name: embeddings)
    monkeypatch.setattr(grounding, "retrieve_top_chunks", retrieve)
    saver = InMemorySaver()
    config = {"configurable": {"thread_id": "employee-a", "db_session": object()}}
    employee = "aaaaaaaa-0000-0000-0000-000000000001"

    first = await graph.build_graph(saver).ainvoke({"query": "Giá vàng hôm nay", "employee_id": employee}, config=config)
    assert first["answer_status"] == "out_of_scope" and first["suggestions"]

    second = await graph.build_graph(saver).ainvoke(
        {"query": "Chính sách nhân viên mới là gì?", "employee_id": employee}, config=config,
    )
    assert second["answer_status"] == "insufficient_evidence"
    assert second["suggestions"] == []  # không mang gợi ý của lượt trước sang
    # Đa truy vấn (gốc + chuẩn hoá + tách ý) nên retrieve gọi >= 1 lần, không còn đúng 1 lần.
    retrieve.assert_awaited()
    assert retrieve.await_count >= 1
