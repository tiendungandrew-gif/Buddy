from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from backend.agents import access


@pytest.mark.asyncio
async def test_access_workflow_waits_then_applies_hr_decision_once(monkeypatch):
    monkeypatch.setattr(access, "workflow", access.build_graph(InMemorySaver()))
    apply = AsyncMock(return_value={"id": uuid4(), "status": "approved"})
    monkeypatch.setattr(access.hr_repo, "decide_approval", apply)
    approval_id, actor_id = uuid4(), uuid4()
    session = object()

    await access.start(approval_id, session)
    await access.start(approval_id, session)
    snapshot = await access.workflow.aget_state(access._config(approval_id, session))
    assert snapshot.next == ("wait_for_hr",)
    apply.assert_not_awaited()

    result = await access.decide(approval_id, session, {
        "status": "approved", "reason": "Confirmed", "actor_user_id": str(actor_id)
    })
    assert result["status"] == "approved"
    apply.assert_awaited_once()
    assert (await access.workflow.aget_state(access._config(approval_id, session))).next == ()
    assert (await access.decide(approval_id, session, {
        "status": "approved", "reason": "Confirmed", "actor_user_id": str(actor_id)
    }))["status"] == "approved"
    apply.assert_awaited_once()


@pytest.mark.asyncio
async def test_access_workflow_replays_committed_decision(monkeypatch):
    monkeypatch.setattr(access, "workflow", access.build_graph(InMemorySaver()))
    monkeypatch.setattr(access.hr_repo, "decide_approval", AsyncMock(return_value=None))
    replay = AsyncMock(return_value={"id": uuid4(), "status": "rejected"})
    monkeypatch.setattr(access.hr_repo, "replay_approval_decision", replay)
    approval_id, actor_id = uuid4(), uuid4()
    session = object()

    result = await access.decide(approval_id, session, {
        "status": "rejected", "reason": "Insufficient scope", "actor_user_id": str(actor_id)
    })
    assert result["status"] == "rejected"
    replay.assert_awaited_once()


@pytest.mark.asyncio
async def test_access_workflow_retries_failed_apply_node(monkeypatch):
    monkeypatch.setattr(access, "workflow", access.build_graph(InMemorySaver()))
    apply = AsyncMock(side_effect=[RuntimeError("database unavailable"), {"id": uuid4(), "status": "approved"}])
    monkeypatch.setattr(access.hr_repo, "decide_approval", apply)
    approval_id, actor_id = uuid4(), uuid4()
    session = object()
    decision = {"status": "approved", "reason": "Confirmed", "actor_user_id": str(actor_id)}

    with pytest.raises(RuntimeError, match="database unavailable"):
        await access.decide(approval_id, session, decision)
    assert (await access.workflow.aget_state(access._config(approval_id, session))).next == ("apply_decision",)
    assert (await access.decide(approval_id, session, decision))["status"] == "approved"
    assert apply.await_count == 2
