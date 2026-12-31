"""Mô phỏng chatbot Buddy trên chunk của bạn: chạy ĐÚNG graph chat thật, chỉ thay DB bằng .chunks.json.

    .venv/bin/python scripts/chat_sim.py out/v03.chunks.json out/c02.chunks.json [-q "câu hỏi"] [--debug]

Giống hệ thống thật (gọi thẳng `backend.agents.graph.agent`): chặn câu giống chỉ thị, viết lại câu hỏi
(LLM), truy xuất vector nhiều biến thể + từ khóa ILIKE, gộp RRF, rerank cosine + từ vựng, ngưỡng
`rag_similarity_threshold`, rồi MỘT lượt LLM chọn loại câu trả lời sau khi thấy căn cứ (có căn cứ / kiến
thức chung / xã giao / ngoài phạm vi) và server kiểm lại; chủ đề nhạy cảm trích nguyên văn. Chunk embed
đúng như lúc nhập kho (cache data/rag-cache).

Khác thật: mọi chunk coi như đang hiệu lực và áp dụng cho mọi nhân viên (không lọc phạm vi/phiên bản),
không có lộ trình cá nhân, không nhớ hội thoại — mỗi câu hỏi độc lập.
`--debug` in biến thể truy vấn, từ khóa và top ứng viên sau rerank kèm điểm so với ngưỡng.
`--threshold 0.4` thử ngưỡng khác mà không sửa .env.
"""

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from scripts.try_rag import load_chunks, rank  # noqa: E402

from backend.agents import graph  # noqa: E402
from backend.agents.nodes import grounding  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.repositories import knowledge as knowledge_repo  # noqa: E402
from backend.services.knowledge import rerank as rerank_module  # noqa: E402
from backend.services.pipeline.embed import DEFAULT_CACHE, chunk_embedding_text, embed_cached  # noqa: E402


def as_rows(chunks: list[dict]) -> list[dict]:
    """Chunk → đúng các cột `retrieve_chunks_in_scope` trả về, như sau khi ingest ghi vào doc_chunks."""
    return [
        dict(
            chunk_id=index + 1, ord=chunk["ord"], content=chunk["content"],
            heading=" · ".join(filter(None, [chunk["section"] or chunk["title"], chunk["pages"]])),
            document_id=uuid5(NAMESPACE_URL, "chat-sim:" + chunk["source"]), title=chunk["title"],
            version="1", source_uri=None, synthetic=False, has_upload=False,
            effective_date=date.today().isoformat(), topic_key="mo-phong", topic_name="Mô phỏng",
            volatility="low", contact_name=None, contact_phone=None, topic_state="ok", stale_note=None,
        )
        for index, chunk in enumerate(chunks)
    ]


class MemoryStore:
    """Thay 2 truy vấn DB của chat: vector (cosine) và từ khóa (ILIKE, điểm = tỷ lệ từ khóa khớp)."""

    def __init__(self, rows: list[dict], vectors: np.ndarray):
        self.rows, self.vectors = rows, vectors
        self.trace: dict = {}

    async def vector(self, session, employee_id, embedding, top_k=None):
        self.trace.setdefault("vector_calls", 0)
        self.trace["vector_calls"] += 1
        hits = rank(np.asarray(embedding), self.vectors, top_k or get_settings().retrieval_top_k)
        return [dict(self.rows[i], similarity=score) for i, score in hits]

    async def lexical(self, session, employee_id, keywords, top_k=None):
        terms = [t.strip() for t in (keywords or []) if t and t.strip()][:8]
        self.trace["lexical_terms"] = terms
        if not terms:
            return []
        scored = []
        for row in self.rows:
            haystack = (row["content"] + "\n" + row["title"]).lower()
            hits = sum(term.lower() in haystack for term in terms)
            if hits:
                scored.append(dict(row, similarity=hits / len(terms)))
        scored.sort(key=lambda r: -r["similarity"])
        return scored[: top_k or get_settings().retrieval_top_k]


def install(store: MemoryStore) -> None:
    """Nối bộ nhớ vào đúng chỗ chat gọi DB; phần còn lại của graph giữ nguyên code thật."""
    grounding.retrieve_top_chunks = store.vector
    knowledge_repo.retrieve_lexical_for_employee = store.lexical

    async def record_injection(session, **kwargs):
        print(f"   ! chunk {kwargs.get('chunk_id')} bị chặn vì giống chỉ thị ({kwargs.get('reason')})")

    async def no_plan(session, employee_id):
        return []

    grounding.record_prompt_injection = record_injection
    grounding.list_checklist = no_plan
    original_rerank = rerank_module.rerank_chunks

    def traced_rerank(chunks, **kwargs):
        ranked = original_rerank(chunks, **kwargs)
        store.trace["reranked"] = ranked
        store.trace["keywords"] = kwargs.get("keywords")
        return ranked

    rerank_module.rerank_chunks = traced_rerank


def print_debug(store: MemoryStore, threshold: float) -> None:
    trace = store.trace
    if not trace:
        print("   (không qua bước truy xuất: câu hỏi bị chặn vì giống chỉ thị)")
        return
    print(f"   biến thể truy vấn: {trace.get('vector_calls', 0)} · từ khóa: {trace.get('keywords') or trace.get('lexical_terms')}")
    for position, chunk in enumerate(trace.get("reranked", [])[:5], 1):
        combined = chunk.get("combined_score", 0.0)
        mark = "✓" if combined >= threshold else "·"
        print(f"   {position}. {mark} gộp {combined:.3f} = 0.7×sim {float(chunk.get('similarity') or 0):.3f}"
              f" + 0.3×từ khóa {chunk.get('lexical_score', 0):.3f}  [{chunk['heading']}]")
    print(f"   ngưỡng {threshold}: xét điểm gộp cao nhất trong top-3")


async def ask(store: MemoryStore, question: str, debug: bool, threshold: float) -> None:
    store.trace = {}
    state = {"query": question, "employee_id": str(uuid4()), "user_id": str(uuid4())}
    result = await graph.agent.ainvoke(state, config={"configurable": {"db_session": None}})
    print(f"\n? {question}\n[{result.get('answer_status')}]\n{result.get('response', '').strip()}")
    if result.get("warning"):
        print(f"⚠ {result['warning']}")
    for citation in result.get("citations") or []:
        print(f"  ↳ {citation['title']} · {citation['section']}")
    if result.get("suggestions"):
        print("  gợi ý: " + " | ".join(result["suggestions"]))
    if debug:
        print_debug(store, threshold)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Mô phỏng chatbot Buddy trên .chunks.json")
    parser.add_argument("chunks", nargs="+", help="Tệp .chunks.json từ pdf_to_markdown.py --chunks")
    parser.add_argument("-q", "--question", action="append", help="Câu hỏi (lặp lại được); bỏ trống để chat liên tục")
    parser.add_argument("--title", help="Tên tài liệu như HR sẽ nhập (mặc định: mục gốc của tài liệu)")
    parser.add_argument("--threshold", type=float, help="Thử ngưỡng khác rag_similarity_threshold trong .env")
    parser.add_argument("--debug", action="store_true", help="In biến thể, từ khóa, điểm từng ứng viên")
    args = parser.parse_args()

    settings = get_settings()
    if args.threshold is not None:
        settings.rag_similarity_threshold = args.threshold
    chunks = load_chunks(args.chunks, args.title)
    texts = [chunk_embedding_text(c["title"], c["section"], c["content"]) for c in chunks]
    vectors = np.asarray(await embed_cached(texts, settings.operational_embedding_name, ROOT / DEFAULT_CACHE))
    store = MemoryStore(as_rows(chunks), vectors)
    install(store)
    print(f"{len(chunks)} chunk · embedding {settings.operational_embedding_name} · "
          f"ngưỡng {settings.rag_similarity_threshold} · LLM theo .env")

    async def questions():
        for question in args.question or []:
            yield question
        if args.question:
            return
        while True:
            try:
                question = (await asyncio.to_thread(input, "\nBạn: ")).strip()
            except EOFError:
                return
            if not question:
                return
            yield question

    async for question in questions():
        await ask(store, question, args.debug, settings.rag_similarity_threshold)


if __name__ == "__main__":
    asyncio.run(main())
