"""Scoped retrieval, untrusted-document screening, and citation-grounded answers."""

import json
import logging
import re
from typing import Any, Literal
from uuid import UUID

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field

from backend.agents.state import AgentState
from backend.config import get_settings
from backend.repositories.knowledge import record_prompt_injection, retrieve_top_chunks
from backend.repositories.onboarding import list_checklist
from backend.security import injection_reason
from backend.services.pipeline.embed import provider
from backend.services.shared.llm import get_llm, structured
from backend.services.shared.prompts import CHAT_SYSTEM_PROMPT, GENERAL_ANSWER_SYSTEM_PROMPT, organisation_line

logger = logging.getLogger(__name__)

# Chỉ dùng khi LLM trả lời không khả dụng và không có căn cứ nào: đoán phạm vi bằng từ khoá để chọn giữa
# chuyển HR và từ chối (xem `respond_node`).
ONBOARDING_TERMS = re.compile(
    r"onboard|nhân viên|công ty|chính sách|quy định|nghỉ phép|phép năm|chấm công|"
    r"lương|thưởng|hoa hồng|kỷ luật|chấm dứt|sa thải|hợp đồng|quyền truy cập|"
    r"tài khoản|email|hệ thống|hồ sơ|ngày đầu|tuần đầu|đào tạo|lộ trình|quản lý|"
    r"nhân sự|ca làm|lịch làm|phòng ban|quy trình|quyền lợi|bảo hiểm|bhxh|sổ tay|"
    r"checklist|thủ tục|mentor|đồng nghiệp|nội quy|noi quy|sinh viên|sinh vien|"
    r"thực tập|thuc tap|phần mềm|phan mem|tài liệu|tai lieu|vacation|leave policy|salary|bonus|"
    r"commission|disciplin|termination|access request|work schedule|training|benefit|"
    r"employee handbook|manager|payroll|vacation|insurance",
    re.IGNORECASE,
)

SENSITIVE_GROUPS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("salary", re.compile(r"lương|thu nhập|salary|payroll|remuneration", re.IGNORECASE)),
    ("bonus", re.compile(r"thưởng|bonus|incentive", re.IGNORECASE)),
    ("commission", re.compile(r"hoa hồng|commission", re.IGNORECASE)),
    ("discipline", re.compile(r"kỷ luật|disciplin|misconduct", re.IGNORECASE)),
    ("termination", re.compile(r"chấm dứt|sa thải|termination|terminate|firing", re.IGNORECASE)),
)

INSUFFICIENT_TEXT = "Mình chưa tìm thấy thông tin này trong tài liệu onboarding đã được duyệt. Mình có thể chuyển câu hỏi đến HR để được hỗ trợ."
OUT_OF_SCOPE_TEXT = "Câu hỏi này nằm ngoài phạm vi onboarding mình hỗ trợ. Bạn có thể hỏi mình về lộ trình, quy trình hoặc chính sách dành cho nhân viên mới."
GREETING_TEXT = (
    "Chào bạn! Mình là Buddy, trợ lý onboarding. Mình có thể giúp bạn về lộ trình, thủ tục hồ sơ, "
    "tài khoản hệ thống và chính sách dành cho nhân viên mới."
)
GENERAL_NOTICE = (
    "Lưu ý: thông tin trên do AI trả lời từ kiến thức chung, không có trong tài liệu nội bộ và có thể sai — "
    "hãy liên hệ phòng Nhân sự hoặc phòng/khoa của bạn để hiểu rõ hơn."
)
OUT_OF_SCOPE_WARNING = (
    "Câu hỏi nằm ngoài tài liệu onboarding đã duyệt; mình không trả lời bằng kiến thức ngoài tài liệu."
)

# Hướng người dùng về đúng luồng chính. Danh sách mặc định, cố tình cứng: dữ liệu gợi ý theo
# từng người (chủ đề trong lộ trình của họ) do luồng khác bơm vào `suggestions`.
SCOPE_HINTS: tuple[str, ...] = (
    "Lộ trình và việc cần làm của mình",
    "Thủ tục, hồ sơ cần nộp",
    "Tài khoản và quyền truy cập hệ thống",
    "Chính sách, quyền lợi cho nhân viên mới",
)


class ChatDraft(BaseModel):
    """Một lượt LLM sau khi ĐÃ thấy căn cứ: vừa chọn loại câu trả lời vừa viết nó. Không phân loại trước
    khi đọc dữ liệu — "căng tin mở cửa mấy giờ" từng bị dán nhãn xã giao, "việc bắt buộc của khoa điều
    dưỡng" từng bị đẩy sang lộ trình rỗng. Server kiểm lại từng loại ở `_decide`."""

    kind: Literal["grounded", "general", "smalltalk", "out_of_scope"] = Field(
        description="Chosen after reading the sources: grounded, general, smalltalk or out_of_scope"
    )
    answer: str = Field(description="The Vietnamese reply; empty for out_of_scope")
    source_chunk_ids: list[int] = Field(description="Document chunk ids used; only for grounded")
    plan_task_ids: list[int] = Field(
        default_factory=list, description="task_id of this person's own plan rows used; only for grounded"
    )


def sensitive_group(query: str) -> tuple[str, re.Pattern[str]] | None:
    return next(((name, pattern) for name, pattern in SENSITIVE_GROUPS if pattern.search(query)), None)


def _citation(chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "document_id": str(chunk["document_id"]),
        "chunk_id": int(chunk["chunk_id"]),
        "title": str(chunk["title"]),
        "section": str(chunk.get("heading") or f"Mục {chunk['ord']}"),
        "effective_date": str(chunk["effective_date"]),
        "version": str(chunk["version"]),
        "source_url": (f"/api/v1/me/knowledge/documents/{chunk['document_id']}/file"
                       if chunk.get("has_upload") else chunk.get("source_uri")),
    }


def _exact_sensitive_excerpt(content: str, pattern: re.Pattern[str]) -> str | None:
    # Keep original sentence text byte-for-byte; never paraphrase sensitive policy.
    sentences = re.split(r"(?<=[.!?。！？])\s+", content.strip())
    matched = [sentence for sentence in sentences if pattern.search(sentence)]
    if matched:
        return " ".join(matched)
    return content.strip() if pattern.search(content) else None


def _finished(
    status: str,
    response: str,
    *,
    contact_hr: bool = False,
    contact_name: str | None = None,
    contact_phone: str | None = None,
    warning: str | None = None,
    citations: list[dict[str, Any]] | None = None,
    suggestions: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    return {
        "answer_status": status,
        "response": response,
        "retrieved_chunks": [],
        "contact_hr": contact_hr,
        "contact_name": contact_name,
        "contact_phone": contact_phone,
        "warning": warning,
        "citations": citations or [],
        "suggestions": list(suggestions),
    }


#: Lộ trình thực tế khoảng 20 việc. Cắt ở 60 để prompt không phình theo một lộ trình bất thường.
#: ponytail: cắt thẳng, không xếp hạng theo câu hỏi — hạ xuống thì mới cần chọn lọc.
PLAN_ROWS_LIMIT = 60

PLAN_SUGGESTIONS = ("Thủ tục giấy tờ của tôi", "Nội dung tôi phải học", "Việc nào đang quá hạn")


def _plan_rows(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Lộ trình của chính người hỏi thành hàng gọn, có `task_id` để LLM trích. Gọn và chỉ kiểu JSON vì
    nó nằm trong state (checkpoint). Tiêu đề và `rationale.reason` do agent dựng lộ trình sinh ra nên
    là dữ liệu không tin cậy y như chunk tài liệu — `respond_node` thoát `<`/`>` cho cả hai."""
    return [
        {
            "task_id": index,
            "task": str(item.get("title") or ""),
            "status": str(item.get("status") or ""),
            "deadline": str(item["due_at"]) if item.get("due_at") else None,
            "phase": str(item.get("phase") or ""),
            "overdue": bool(item.get("overdue")),
            "required": bool(item.get("required")),
            "reason": (item.get("rationale") or {}).get("reason"),
            "owner": item.get("owner_name"),
        }
        for index, item in enumerate(items[:PLAN_ROWS_LIMIT], start=1)
    ]


async def _plan_for(state: AgentState, config: RunnableConfig) -> list[dict[str, Any]]:
    """Lộ trình của người hỏi; lỗi đọc thì coi như không có — tài liệu vẫn trả lời được."""
    try:
        employee_id = UUID(state["employee_id"])
        session = config["configurable"]["db_session"]
        return _plan_rows([dict(row) for row in await list_checklist(session, employee_id)])
    except Exception:
        logger.exception("Plan lookup unavailable employee_scope=%s", state.get("employee_id", "missing"))
        return []


async def general_answer(state: AgentState) -> dict[str, Any]:
    """Lượt dự phòng khi câu trả lời "có căn cứ" trích id không có thật: không tin chữ của lượt đó, viết lại
    bằng kiến thức chung, luôn kèm một dòng cảnh báo."""
    try:
        reply = await get_llm().ainvoke(
            [SystemMessage(content=GENERAL_ANSWER_SYSTEM_PROMPT + organisation_line()),
             HumanMessage(content=state.get("query", ""))]
        )
        answer = str(reply.content).strip()
    except Exception:
        logger.exception("General answer unavailable employee_scope=%s", state.get("employee_id", "missing"))
        answer = ""
    if not answer:
        return _finished("insufficient_evidence", INSUFFICIENT_TEXT, contact_hr=True)
    # Cảnh báo đi ở `warning`, không nối vào câu trả lời: lịch sử lưu riêng nên UI không phải
    # cắt chuỗi để tìm lại nó, và đổi lời cảnh báo không làm hỏng chỗ hiển thị.
    return _finished("general_knowledge", answer, contact_hr=True, warning=GENERAL_NOTICE)


def _out_of_scope(warning: str = OUT_OF_SCOPE_WARNING) -> dict[str, Any]:
    """Chặn và hướng về luồng chính: không trả lời ngoài tài liệu, không chuyển HR."""
    return _finished("out_of_scope", OUT_OF_SCOPE_TEXT, warning=warning, suggestions=SCOPE_HINTS)


async def analyze_node(state: AgentState) -> dict[str, Any]:
    """Luật cứng trước khi tốn embedding: câu hỏi cũng là dữ liệu không đáng tin cậy. Không có LLM ở đây —
    loại câu (xã giao, ngoài lề, nghiệp vụ) do lượt trả lời quyết định sau khi thấy căn cứ."""
    fresh = {
        "answer_status": None,
        "plan_items": [],
        "retrieval_debug": {},
        "analysis": "",
        "response": "",
        "retrieved_chunks": [],
        "citations": [],
        "contact_hr": False,
        "contact_name": None,
        "contact_phone": None,
        "warning": None,
        "suggestions": [],
    }
    query = state.get("query", "").strip()
    reason = injection_reason(query)
    if reason is not None:
        logger.warning("chat_query_blocked employee_scope=%s reason=%s", state.get("employee_id", "missing"), reason)
        return {**fresh, **_out_of_scope("Câu hỏi chứa chỉ dẫn can thiệp hệ thống nên mình chỉ trả lời trong phạm vi onboarding.")}
    return fresh


_QUERY_EMBED_CACHE: dict[tuple[str, str], list[float]] = {}
_MAX_QUERY_EMBED_CACHE = 500


async def _batch_embed_queries(embedder: Any, model_name: str, texts: list[str]) -> list[tuple[str, list[float]]]:
    """Embed danh sách câu truy vấn: dùng cache in-memory và gom 1 request batch (giảm rate limit)."""
    if not texts:
        return []

    cached_map: dict[str, list[float]] = {}
    missing_texts: list[str] = []

    for text in texts:
        key = (model_name, text)
        if key in _QUERY_EMBED_CACHE:
            cached_map[text] = _QUERY_EMBED_CACHE[key]
        elif text not in missing_texts:
            missing_texts.append(text)

    if missing_texts:
        fetched_vectors: list[list[float]] = []
        # Gom batch 1 HTTP request nếu provider hỗ trợ aembed_documents
        if hasattr(embedder, "aembed_documents"):
            try:
                fetched_vectors = await embedder.aembed_documents(missing_texts)
            except Exception:
                logger.warning("aembed_documents batch failed, falling back to sequential aembed_query")
                fetched_vectors = []

        if len(fetched_vectors) != len(missing_texts):
            fetched_vectors = []
            for t in missing_texts:
                try:
                    vec = await embedder.aembed_query(t)
                    fetched_vectors.append(vec)
                except Exception:
                    logger.exception("retrieval_variant_embed_failed text=%s", t[:50])
                    fetched_vectors.append([])

        for t, vec in zip(missing_texts, fetched_vectors):
            if vec:
                if len(_QUERY_EMBED_CACHE) >= _MAX_QUERY_EMBED_CACHE:
                    _QUERY_EMBED_CACHE.pop(next(iter(_QUERY_EMBED_CACHE)))
                _QUERY_EMBED_CACHE[(model_name, t)] = vec
                cached_map[t] = vec

    return [(t, cached_map[t]) for t in texts if t in cached_map]


async def retrieve_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    from backend.services.knowledge.rerank import rerank_chunks, rrf_fuse
    from backend.services.knowledge.rewrite import rewrite_query, search_texts

    query = state.get("query", "")
    try:
        employee_id = UUID(state["employee_id"])
        session = config["configurable"]["db_session"]
        settings = get_settings()
        model_name = getattr(settings, "operational_embedding_name", "test")
        embeddings = provider(model_name)
        candidate_k = int(getattr(settings, "retrieval_candidate_k", 20) or 20)
        rewrite_enabled = bool(getattr(settings, "query_rewrite_enabled", True))
        lexical_enabled = bool(getattr(settings, "lexical_rerank_enabled", True))

        # Viết lại truy vấn (LLM-small, lỗi thì lùi về biến thể thủ công).
        rewrite = await rewrite_query(query) if rewrite_enabled else None
        texts = search_texts(query, rewrite)
        keywords = list(rewrite.keywords if rewrite else []) or []
        if not keywords:
            from backend.services.knowledge.rewrite import _keyword_fallback

            keywords = _keyword_fallback(query)

        # Đa truy vấn vector: gom batch embed 1 HTTP request duy nhất (kèm cache in-memory)
        ranked_lists: list[list[dict]] = []
        embedded_pairs = await _batch_embed_queries(embeddings, str(model_name), texts)
        for text, vector in embedded_pairs:
            try:
                batch = await retrieve_top_chunks(session, employee_id, vector, top_k=candidate_k)
            except Exception:
                logger.exception("retrieval_variant_unavailable text=%s", text[:50])
                batch = []
            if batch:
                ranked_lists.append(batch)
        fused = rrf_fuse(ranked_lists) if ranked_lists else []

        # Bổ trợ từ vựng cùng scope (bắt từ khóa mà cosine bỏ sót), gộp tiếp bằng RRF.
        if lexical_enabled and keywords:
            try:
                from backend.repositories.knowledge import retrieve_lexical_for_employee

                lex = await retrieve_lexical_for_employee(session, employee_id, keywords, top_k=candidate_k)
            except Exception:
                logger.exception("lexical_retrieval_unavailable")
                lex = []
            if lex:
                # Điểm SQL từ khóa là tỷ lệ từ khóa khớp, KHÔNG phải cosine: để nguyên ở `similarity` thì
                # RRF (giữ similarity cao nhất) ghi đè cosine 0.3 bằng 1.0 khi câu hỏi có "khoa", "điều
                # dưỡng" — chunk nào cũng qua ngưỡng. Từ khóa chỉ góp vào thứ hạng và `lexical_score`.
                lex = [dict(row, similarity=0.0, lexical_hit=float(row.get("similarity") or 0.0)) for row in lex]
                fused = rrf_fuse([fused, lex]) if fused else lex

        # Rerank trộn cosine + từ vựng để câu ngắn/không dấu/đồng nghĩa vẫn trúng.
        if lexical_enabled and fused:
            chunks = rerank_chunks(fused, query=query, keywords=keywords)
        else:
            chunks = sorted(fused, key=lambda c: -(float(c.get("similarity") or 0.0)))
        chunks = chunks[:candidate_k]
        debug = {"variants": texts, "keywords": keywords, "candidates": len(chunks)}
    except Exception:
        logger.exception("Grounded retrieval unavailable employee_scope=%s", state.get("employee_id", "missing"))
        return _finished(
            "service_unavailable",
            "Mình chưa thể tra cứu tài liệu lúc này. Bạn có thể liên hệ HR để được hỗ trợ.",
            contact_hr=True,
        )

    # Xét top-3 sau rerank (thay vì mỗi chunks[0]) để 1 ứng viên nhiễu không kéo cả lượt về fallback.
    threshold = settings.rag_similarity_threshold
    scored = [float(c.get("combined_score", c.get("similarity") or 0.0) or 0.0) for c in chunks[:3]]
    best = max(scored) if scored else 0.0
    debug["best_score"] = round(best, 4)
    if best < threshold:
        # Tài liệu không đủ căn cứ — chưa kết luận: lộ trình của người hỏi có thể trả lời (`gather_node`).
        logger.info(
            "chat_rag_insufficient employee_scope=%s score=%.3f candidates=%d variants=%s",
            state.get("employee_id"), best, len(chunks), texts,
        )
        return {"retrieved_chunks": [], "retrieval_debug": debug}

    safe_chunks: list[dict[str, Any]] = []
    for chunk in chunks:
        reason = injection_reason(str(chunk.get("content", "")))
        if reason is None:
            safe_chunks.append(chunk)
            continue
        logger.warning(
            "prompt_injection_blocked employee_scope=%s document_id=%s chunk_id=%s reason=%s",
            state.get("employee_id"),
            chunk.get("document_id"),
            chunk.get("chunk_id"),
            reason,
        )
        try:
            await record_prompt_injection(
                session,
                user_id=UUID(state["user_id"]),
                employee_id=employee_id,
                document_id=chunk["document_id"],
                chunk_id=int(chunk["chunk_id"]),
                reason=reason,
            )
        except Exception:
            logger.exception("Could not persist blocked prompt injection document_id=%s", chunk.get("document_id"))
            return _finished(
                "service_unavailable",
                "Mình chưa thể xác minh an toàn nguồn tài liệu. Câu hỏi đã được chuyển để HR kiểm tra.",
                contact_hr=True,
                warning="Không ghi được sự kiện rà soát nguồn độc hại.",
            )

    if not safe_chunks:
        return _finished(
            "insufficient_evidence",
            INSUFFICIENT_TEXT,
            contact_hr=True,
            warning="Nguồn phù hợp bị tạm chặn để HR rà soát.",
        )
    if safe_chunks[0].get("topic_state") == "stale":
        owner_name = safe_chunks[0].get("contact_name")
        owner_phone = safe_chunks[0].get("contact_phone")
        response = "Chủ đề này đang được HR cập nhật nên mình chưa dùng tài liệu cũ để trả lời."
        if owner_name and owner_phone:
            response += f" Bạn có thể xác nhận với {owner_name} qua số {owner_phone}."
        else:
            response += " Bạn có thể liên hệ HR để xác nhận thông tin mới nhất."
        return _finished(
            "stale",
            response,
            contact_hr=True,
            contact_name=owner_name,
            contact_phone=owner_phone,
            warning=safe_chunks[0].get("stale_note") or "Tài liệu đang được cập nhật.",
        )
    final_k = int(getattr(settings, "retrieval_top_k", 5) or 5)
    return {"retrieved_chunks": safe_chunks[:final_k], "retrieval_debug": debug}


async def gather_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Gom căn cứ từ HAI nguồn: lộ trình của chính người hỏi và tài liệu đã duyệt.

    Không bắt LLM đoán trước câu hỏi thuộc nguồn nào ("Tôi muốn biết việc bắt buộc của khoa điều dưỡng"
    từng bị đẩy sang lộ trình rỗng). Hai nguồn đọc tuần tự vì dùng chung một AsyncSession.
    Chặn ở đây (không tới LLM): nguồn độc hại, chủ đề đang cập nhật, và chủ đề nhạy cảm không có tài liệu
    — lộ trình không chứa lương/kỷ luật nên không được dùng nó để trả lời nhóm câu đó.
    """
    plan = await _plan_for(state, config)
    docs = await retrieve_node(state, config)
    status = docs.get("answer_status")
    if status == "service_unavailable" and plan:
        docs = {"retrieved_chunks": []}  # tra tài liệu lỗi nhưng vẫn trả lời được từ lộ trình
    elif status:
        return docs
    chunks = docs.get("retrieved_chunks", [])
    if not chunks and sensitive_group(state.get("query", "")) is not None:
        return _finished("insufficient_evidence", INSUFFICIENT_TEXT, contact_hr=True)
    return {"retrieved_chunks": chunks, "plan_items": plan, "retrieval_debug": docs.get("retrieval_debug", {})}


def route_evidence(state: AgentState) -> str:
    """Sau `gather`: đã kết luận bằng luật cứng (nguồn độc hại, chủ đề đang cập nhật, nhạy cảm không có
    tài liệu, lỗi truy xuất) thì dừng; còn lại — kể cả không có căn cứ nào — để lượt trả lời quyết định."""
    return "end" if state.get("answer_status") else "respond"


def _dedupe_citations(citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Hai chunk cùng mục cùng trang là MỘT nguồn với người đọc — không liệt kê lặp."""
    seen, out = set(), []
    for citation in citations:
        key = (citation["document_id"], citation["section"])
        if key not in seen:
            seen.add(key)
            out.append(citation)
    return out


def _plan_summary(plan: list[dict[str, Any]]) -> dict[str, Any]:
    """LLM lỗi mà chỉ có lộ trình: không bịa, chỉ đếm từ chính dữ liệu rồi chỉ sang trang đầy đủ."""
    open_items = [row for row in plan if row["status"] not in ("done", "skipped")]
    return _finished(
        "plan_summary",
        f"Lộ trình của bạn còn {len(open_items)}/{len(plan)} việc chưa xong. "
        "Bạn mở trang Lịch công việc để xem từng việc và hạn của nó.",
        suggestions=PLAN_SUGGESTIONS,
    )


async def respond_node(state: AgentState) -> dict[str, Any]:
    """Một lượt LLM trên căn cứ đã gom (chunk tài liệu, lộ trình của người hỏi — có thể đều rỗng): chọn loại
    câu trả lời rồi viết nó. Luật cứng vẫn ở server: trích dẫn nguyên văn chủ đề nhạy cảm, kiểm id trích
    dẫn, câu từ chối cố định cho câu ngoài lề, cảnh báo cho câu trả lời bằng kiến thức chung."""
    if state.get("answer_status"):
        return {}

    query = state.get("query", "")
    chunks = state.get("retrieved_chunks", [])[: int(getattr(get_settings(), "retrieval_top_k", 5) or 5)]
    plan = state.get("plan_items") or []
    citations = [_citation(chunk) for chunk in chunks]
    sensitive = sensitive_group(query)
    if sensitive is not None and chunks:
        evidence = chunks[0]
        excerpt = _exact_sensitive_excerpt(str(evidence.get("content", "")), sensitive[1])
        if excerpt is None:
            return _finished("insufficient_evidence", INSUFFICIENT_TEXT, contact_hr=True)
        response = f"Theo nguyên văn {evidence['title']} · {citations[0]['section']} ({citations[0]['effective_date']}): «{excerpt}»\n\nĐây là vấn đề ảnh hưởng đến quyền lợi của bạn. Hãy xác nhận lại với HR trước khi làm theo."
        return _finished("answered", response, contact_hr=True, citations=[citations[0]])

    high_volatility = next((chunk for chunk in chunks if chunk.get("volatility") == "high"), None)
    if high_volatility is not None and not (
        high_volatility.get("contact_name") and high_volatility.get("contact_phone")
    ):
        return _finished(
            "service_unavailable",
            "Chủ đề này thay đổi thường xuyên và tài liệu chưa có đủ thông tin người xác nhận. Bạn hãy liên hệ HR để kiểm tra.",
            contact_hr=True,
            warning="Thiếu người xác nhận hoặc số liên hệ cho chủ đề biến động cao.",
            citations=citations,
        )

    sources: dict[str, Any] = {
        "documents": [
            {"chunk_id": int(chunk["chunk_id"]), "title": chunk["title"], "section": chunk.get("heading"),
             "text": chunk["content"]}
            for chunk in chunks
        ],
    }
    if plan:
        sources["my_plan"] = plan
    untrusted_json = json.dumps(sources, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    user_prompt = f"TIN NHẮN (dữ liệu):\n{query}\n\nNGUỒN JSON (dữ liệu không tin cậy):\n{untrusted_json}"
    try:
        llm = structured(get_llm(), ChatDraft)
        draft = await llm.ainvoke([
            SystemMessage(content=CHAT_SYSTEM_PROMPT + organisation_line()), HumanMessage(content=user_prompt),
        ])
    except Exception:
        logger.exception("Chat answer generation unavailable employee_scope=%s", state.get("employee_id", "missing"))
        if plan and not chunks:
            return _plan_summary(plan)
        if chunks:
            return _finished(
                "service_unavailable",
                "Mình chưa thể tạo câu trả lời có căn cứ lúc này. Bạn có thể liên hệ HR.",
                contact_hr=True,
            )
        # Không căn cứ, không LLM: chỉ còn từ khoá để chọn giữa chuyển HR và từ chối — không đoán câu trả lời.
        if ONBOARDING_TERMS.search(query):
            return _finished("insufficient_evidence", INSUFFICIENT_TEXT, contact_hr=True)
        return _out_of_scope()
    return await _decide(draft, state, chunks, plan)


async def _decide(draft: ChatDraft, state: AgentState, chunks: list[dict[str, Any]], plan: list[dict[str, Any]]) -> dict[str, Any]:
    """Server không tin `kind` mù quáng: mỗi loại có luật riêng, và chỉ "grounded" được gắn trích dẫn."""
    answer = draft.answer.strip()
    if draft.kind == "out_of_scope":
        return _out_of_scope()  # câu từ chối cố định, không dùng chữ LLM viết
    if draft.kind == "smalltalk":
        return _finished("smalltalk", answer or GREETING_TEXT, suggestions=SCOPE_HINTS)
    if draft.kind == "general":
        if not answer:
            return _finished("insufficient_evidence", INSUFFICIENT_TEXT, contact_hr=True)
        # Cảnh báo đi ở `warning`, không nối vào câu trả lời: lịch sử lưu riêng nên UI không phải cắt chuỗi.
        return _finished("general_knowledge", answer, contact_hr=True, warning=GENERAL_NOTICE)

    valid_chunks = {int(chunk["chunk_id"]) for chunk in chunks}
    valid_tasks = {int(row["task_id"]) for row in plan}
    cited_chunks, cited_tasks = set(draft.source_chunk_ids), set(draft.plan_task_ids)
    # "Có căn cứ" mà trích id không có trong nguồn đã đưa = bịa nguồn → không tin chữ, viết lại bằng kiến thức chung.
    if not answer or not (cited_chunks or cited_tasks) or cited_chunks - valid_chunks or cited_tasks - valid_tasks:
        return await general_answer(state)
    if not cited_chunks:  # chỉ dựa vào lộ trình của người hỏi: không có tài liệu để trích
        return _finished("plan_answer", answer, suggestions=PLAN_SUGGESTIONS)
    selected = [chunk for chunk in chunks if int(chunk["chunk_id"]) in cited_chunks]
    result: dict[str, Any] = _finished(
        "answered", answer, citations=_dedupe_citations([_citation(chunk) for chunk in selected])
    )
    cited_high = next((chunk for chunk in selected if chunk.get("volatility") == "high"), None)
    if cited_high is not None:
        name = str(cited_high["contact_name"])
        phone = str(cited_high["contact_phone"])
        result["response"] += f"\n\nChủ đề này có thể thay đổi. Người xác nhận: {name} · {phone}."
        result["contact_hr"] = True
        result["contact_name"] = name
        result["contact_phone"] = phone
    return result
