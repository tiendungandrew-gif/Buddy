"""Opt-in persistence check on a disposable PostgreSQL database."""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from backend.agents import access, graph
from backend.agents.nodes import grounding


@pytest.fixture
def checkpoint_url():
    url = os.getenv("CREDENTIAL_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set CREDENTIAL_TEST_DATABASE_URL to a disposable migrated PostgreSQL database")
    if "test" not in url.rsplit("/", 1)[-1]:
        pytest.fail("Checkpoint test requires an explicitly named test database")
    return url


@pytest.mark.asyncio
async def test_access_interrupt_survives_checkpointer_restart(monkeypatch, checkpoint_url):
    url = checkpoint_url

    approval_id, actor_id = uuid4(), uuid4()
    decision = {"status": "approved", "reason": "HR confirmed", "actor_user_id": str(actor_id)}
    apply = AsyncMock(return_value={"id": approval_id, "status": "approved"})
    monkeypatch.setattr(access.hr_repo, "decide_approval", apply)

    async with AsyncPostgresSaver.from_conn_string(url) as saver:
        await saver.setup()
        monkeypatch.setattr(access, "workflow", access.build_graph(saver))
        await access.start(approval_id, object())

    async with AsyncPostgresSaver.from_conn_string(url) as saver:
        monkeypatch.setattr(access, "workflow", access.build_graph(saver))
        assert (await access.decide(approval_id, object(), decision))["status"] == "approved"
        apply.assert_awaited_once()
        await saver.adelete_thread(f"access:{approval_id}")


@pytest.mark.asyncio
async def test_chat_discards_previous_answer_after_checkpointer_restart(monkeypatch, checkpoint_url):
    # Lượt đầu: chưa vá truy xuất nên tra cứu hỏng (db_session giả) → service_unavailable.
    monkeypatch.setattr(grounding, "get_llm", lambda: (_ for _ in ()).throw(RuntimeError("no llm")))
    thread_id = str(uuid4())
    config = {"configurable": {"thread_id": thread_id, "db_session": object()}}
    async with AsyncPostgresSaver.from_conn_string(checkpoint_url) as saver:
        await saver.setup()
        first = await graph.build_graph(saver).ainvoke({"query": "Giá vàng hôm nay"}, config=config)
        assert first["answer_status"] == "service_unavailable"

    settings = SimpleNamespace(
        operational_embedding_name="test",
        rag_similarity_threshold=0.72, rag_out_of_scope_threshold=0.45,
    )
    retrieve = AsyncMock(return_value=[{"similarity": 0.6}])
    monkeypatch.setattr(grounding, "get_settings", lambda: settings)
    monkeypatch.setattr(grounding, "provider", lambda _name: SimpleNamespace(aembed_query=AsyncMock(return_value=[0.0])))
    monkeypatch.setattr(grounding, "retrieve_top_chunks", retrieve)

    async with AsyncPostgresSaver.from_conn_string(checkpoint_url) as saver:
        second = await graph.build_graph(saver).ainvoke({
            "query": "Chính sách nhân viên mới là gì?",
            "employee_id": "aaaaaaaa-0000-0000-0000-000000000001",
        }, config=config)
        assert second["answer_status"] == "insufficient_evidence"
        retrieve.assert_awaited()  # mỗi biến thể câu hỏi một lượt truy xuất
        await saver.adelete_thread(thread_id)
