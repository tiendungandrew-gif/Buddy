from __future__ import annotations

from typing import TypedDict


class AgentState(TypedDict, total=False):
    """State schema cho LangGraph agent.

    Mỗi node đọc và ghi vào state này.
    total=False cho phép tất cả fields là optional.
    """

    query: str
    context: str
    analysis: str
    response: str
    error: str
    metadata: dict
    employee_id: str
    role: str
    user_id: str
    retrieved_chunks: list[dict]
    plan_items: list[dict]  # lộ trình của người hỏi, hàng gọn (`grounding._plan_rows`)
    citations: list[dict]
    answer_status: str | None
    contact_hr: bool
    contact_name: str | None
    contact_phone: str | None
    warning: str | None
    suggestions: list[str]
    retrieval_debug: dict
