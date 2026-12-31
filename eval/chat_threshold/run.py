"""Hiệu chỉnh `rag_similarity_threshold` của chat: `python -m eval.chat_threshold.run` (cần OPENAI_API_KEY).

Chunk của eval/datasets/pdf-extract (PDF → Markdown → chunk theo cấu trúc, đúng như ingest) đi qua ĐÚNG
`grounding.retrieve_node` thật — viết lại câu hỏi (LLM), nhiều biến thể, từ khóa, RRF, rerank — chỉ DB được
thay bằng bộ nhớ (scripts/chat_sim). Chỉ dùng câu có `expect` answered (P*, ghi mục chứa đáp án) và
general_knowledge (N*: câu nghiệp vụ hợp lý nhưng tài liệu KHÔNG có — đúng nhóm ngưỡng phải chặn). Câu xã
giao / ngoài lề do lượt trả lời xử lý, đo ở eval/chat_e2e. Điểm xét ngưỡng = điểm gộp cao nhất trong
top-3 (`retrieval_debug.best_score`).

Ghi eval/results/chat_threshold.md: điểm từng câu, có trúng mục đúng trong top-5 không, và bảng quét ngưỡng.
Bộ nhỏ (20 + 8 câu, 2 tài liệu): đủ để chọn vùng ngưỡng hợp lý, chưa đủ để khẳng định độ chính xác.
"""

import asyncio
import json
import sys
from pathlib import Path
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from scripts.chat_sim import MemoryStore, as_rows, install  # noqa: E402

from backend.agents.nodes import grounding  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.services.pipeline.chunk import chunk_markdown  # noqa: E402
from backend.services.pipeline.embed import DEFAULT_CACHE, chunk_embedding_text, embed_cached  # noqa: E402
from backend.services.pipeline.extract import extract_pdf_markdown  # noqa: E402

DOCS = ROOT / "eval" / "datasets" / "pdf-extract"
QUESTIONS = ROOT / "eval" / "datasets" / "chat-threshold" / "questions.jsonl"
OUT = ROOT / "eval" / "results" / "chat_threshold.md"


def document_chunks() -> list[dict]:
    chunks = []
    for pdf in sorted(DOCS.glob("*.pdf")):
        parts = chunk_markdown(extract_pdf_markdown(pdf.read_bytes(), pdf.name).markdown)
        title = parts[0].section.split(" > ")[0] if parts and parts[0].section else pdf.stem
        chunks += [
            {"ord": i, "section": c.section, "pages": c.page_label, "content": c.content, "source": pdf.name,
             "title": title}
            for i, c in enumerate(parts)
        ]
    return chunks


async def main() -> None:
    settings = get_settings()
    chunks = document_chunks()
    texts = [chunk_embedding_text(c["title"], c["section"], c["content"]) for c in chunks]
    vectors = np.asarray(await embed_cached(texts, settings.operational_embedding_name, ROOT / DEFAULT_CACHE))
    install(MemoryStore(as_rows(chunks), vectors))
    configured = settings.rag_similarity_threshold
    settings.rag_similarity_threshold = 0.0  # lấy điểm của mọi câu; ngưỡng quét ở dưới
    rows = []
    cases = map(json.loads, QUESTIONS.read_text(encoding="utf-8").splitlines())
    for case in (c for c in cases if c["expect"] in ("answered", "general_knowledge") and c["id"][0] in "PN"):
        state = {"query": case["question"], "employee_id": str(uuid4()), "user_id": str(uuid4())}
        result = await grounding.retrieve_node(state, {"configurable": {"db_session": None}})
        headings = [c["heading"] for c in result.get("retrieved_chunks", [])]
        hit = any(section in heading for section in case["sections"] for heading in headings)
        rows.append(dict(case, score=result.get("retrieval_debug", {}).get("best_score", 0.0), hit=hit,
                         top=headings[0] if headings else ""))
        print(f"{case['id']} {rows[-1]['score']:.3f} {'trúng' if hit else '-':5} {case['question']}", flush=True)

    positives = [r for r in rows if r["sections"]]
    negatives = [r for r in rows if not r["sections"]]
    sweep = []
    for step in range(10, 71):
        threshold = round(step / 100, 2)
        answered = sum(r["score"] >= threshold and r["hit"] for r in positives) / len(positives)
        rejected = sum(r["score"] < threshold for r in negatives) / len(negatives)
        sweep.append((threshold, answered, rejected, (answered + rejected) / 2))
    best = max(sweep, key=lambda row: (row[3], row[0]))  # hòa thì chọn ngưỡng cao hơn (an toàn hơn)

    lines = [
        "# Hiệu chỉnh ngưỡng truy xuất chat", "",
        f"Embedding `{settings.operational_embedding_name}` · {len(chunks)} chunk · {len(positives)} câu có đáp án,"
        f" {len(negatives)} câu tài liệu không có · ngưỡng đang cấu hình {configured}.", "",
        f"**Ngưỡng tốt nhất trên bộ này: {best[0]}** — trả lời đúng mục {best[1]:.0%}, chặn {best[2]:.0%}.", "",
        "| Câu | Điểm | Trúng mục (top-5) | Mục đứng đầu | Câu hỏi |", "| --- | --- | --- | --- | --- |",
        *[f"| {r['id']} | {r['score']:.3f} | {'✓' if r['hit'] else ('—' if not r['sections'] else '✗')} | "
          f"{r['top']} | {r['question']} |" for r in rows],
        "", "| Ngưỡng | Câu có đáp án được trả lời đúng mục | Câu không có đáp án bị chặn | Trung bình |",
        "| --- | --- | --- | --- |",
        *[f"| {t} | {a:.0%} | {r:.0%} | {m:.0%} |" for t, a, r, m in sweep if round(t * 100) % 5 == 0],
    ]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nNgưỡng tốt nhất {best[0]}: trả lời đúng {best[1]:.0%}, chặn {best[2]:.0%} → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    asyncio.run(main())
