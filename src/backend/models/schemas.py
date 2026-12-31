from typing import Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000, description="Tin nhắn từ user")


class Citation(BaseModel):
    document_id: str
    chunk_id: int
    title: str
    section: str
    effective_date: str
    version: str
    source_url: str | None = None


class ChatResponse(BaseModel):
    response: str = Field(..., description="Phản hồi từ agent")
    analysis: str = Field(default="", description="Phân tích nội bộ")
    # `plan_*` và `no_plan`: câu trả lời dựng từ lộ trình của chính người hỏi, không từ tài liệu
    # (xem `agents.nodes.grounding.plan_answer`). Không có citation vì nguồn là dữ liệu của họ.
    status: Literal[
        "answered", "smalltalk", "general_knowledge", "insufficient_evidence", "out_of_scope", "stale",
        "service_unavailable", "plan_answer", "plan_summary", "no_plan",
    ] = "answered"
    citations: list[Citation] = Field(default_factory=list)
    contact_hr: bool = False
    contact_name: str | None = None
    contact_phone: str | None = None
    warning: str | None = None
    # Hướng người dùng về luồng chính khi câu hỏi ngoài phạm vi tài liệu.
    suggestions: list[str] = Field(default_factory=list)
