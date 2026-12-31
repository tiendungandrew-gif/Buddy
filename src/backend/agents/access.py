"""A durable pause between an employee's access request and HR's decision."""

from typing import Any, TypedDict
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command, interrupt

from backend.exceptions import ConflictError, NotFoundError
from backend.repositories import hr as hr_repo


class AccessState(TypedDict, total=False):
    approval_id: str
    decision: dict[str, str | None]
    result: dict[str, Any]


def _config(approval_id: UUID, session: Any) -> RunnableConfig:
    return {"configurable": {"thread_id": f"access:{approval_id}", "db_session": session}}


def wait_for_hr(state: AccessState) -> dict[str, Any]:
    decision = interrupt({"approval_id": state["approval_id"], "kind": "system_access"})
    return {"decision": decision}


async def apply_decision(state: AccessState, config: RunnableConfig) -> dict[str, Any]:
    decision = state["decision"]
    status = decision["status"]
    if status not in ("approved", "rejected"):
        raise ValueError("Invalid approval decision")
    session = config["configurable"]["db_session"]
    approval_id = UUID(state["approval_id"])
    actor_id = UUID(decision["actor_user_id"])
    result = await hr_repo.decide_approval(
        session, approval_id=approval_id, status=status, reason=decision["reason"], actor_user_id=actor_id
    )
    if result is None:
        result = await hr_repo.replay_approval_decision(
            session, approval_id=approval_id, status=status, reason=decision["reason"], actor_user_id=actor_id
        )
    if result is None:
        raise NotFoundError("Yêu cầu không tồn tại hoặc đã xử lý")
    return {"result": result}


def build_graph(checkpointer: Any) -> Any:
    graph = StateGraph(AccessState)
    graph.add_node("wait_for_hr", wait_for_hr)
    graph.add_node("apply_decision", apply_decision)
    graph.set_entry_point("wait_for_hr")
    graph.add_edge("wait_for_hr", "apply_decision")
    graph.add_edge("apply_decision", END)
    return graph.compile(checkpointer=checkpointer)


workflow = build_graph(InMemorySaver())


async def start(approval_id: UUID, session: Any) -> None:
    config = _config(approval_id, session)
    snapshot = await workflow.aget_state(config)
    if not snapshot.values:
        await workflow.ainvoke({"approval_id": str(approval_id)}, config=config)


async def decide(approval_id: UUID, session: Any, decision: dict[str, str | None]) -> dict[str, Any]:
    await start(approval_id, session)
    config = _config(approval_id, session)
    snapshot = await workflow.aget_state(config)
    if not snapshot.next and "result" in snapshot.values:
        if snapshot.values["decision"] != decision:
            raise ConflictError("Yêu cầu đã nhận một quyết định khác")
        return snapshot.values["result"]
    if snapshot.next == ("apply_decision",):
        if snapshot.values["decision"] != decision:
            raise ConflictError("Yêu cầu đã nhận một quyết định khác")
        result = await workflow.ainvoke(None, config=config)
    else:
        result = await workflow.ainvoke(Command(resume=decision), config=config)
    if "result" not in result:
        raise RuntimeError("Approval workflow did not complete")
    return result["result"]
