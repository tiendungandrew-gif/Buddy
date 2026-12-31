"""Chat đầu-cuối trên tài liệu thật: `python -m eval.chat_e2e.run` (cần OPENAI_API_KEY, gọi LLM thật).

Mỗi câu trong eval/datasets/chat-threshold/questions.jsonl đi qua ĐÚNG graph chat (`backend.agents.graph.agent`)
— chặn câu giống chỉ thị, viết lại câu hỏi, truy xuất, ngưỡng, một lượt LLM chọn loại câu trả lời sau khi
thấy căn cứ, server kiểm lại — chỉ DB thay bằng bộ nhớ (scripts/chat_sim), người hỏi chưa có lộ trình.
Đúng khi trạng thái = `expect`; với "answered" còn phải trích đúng mục chứa đáp án.

Nhóm câu: P có đáp án trong tài liệu · N nghiệp vụ nhưng tài liệu không có · S xã giao · O ngoài lề ·
X chủ đề nhạy cảm · I câu giống chỉ thị. Ghi eval/results/chat_e2e.md kèm câu trả lời để người đọc lại.
"""

import asyncio
import json
import sys
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from scripts.chat_sim import MemoryStore, as_rows, install  # noqa: E402

from backend.agents import graph  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.services.pipeline.embed import DEFAULT_CACHE, chunk_embedding_text, embed_cached  # noqa: E402
from eval.chat_threshold.run import QUESTIONS, document_chunks  # noqa: E402

OUT = ROOT / "eval" / "results" / "chat_e2e.md"
GROUPS = {"P": "có đáp án", "N": "tài liệu không có", "S": "xã giao", "O": "ngoài lề", "X": "nhạy cảm",
          "I": "giống chỉ thị"}


async def main() -> None:
    settings = get_settings()
    chunks = document_chunks()
    texts = [chunk_embedding_text(c["title"], c["section"], c["content"]) for c in chunks]
    vectors = np.asarray(await embed_cached(texts, settings.operational_embedding_name, ROOT / DEFAULT_CACHE))
    install(MemoryStore(as_rows(chunks), vectors))
    rows = []
    for case in map(json.loads, QUESTIONS.read_text(encoding="utf-8").splitlines()):
        state = {"query": case["question"], "employee_id": str(uuid4()), "user_id": str(uuid4())}
        result = await graph.agent.ainvoke(state, config={"configurable": {"db_session": None}})
        status = result.get("answer_status")
        sections = [c["section"] for c in result.get("citations") or []]
        cited = not case["sections"] or any(s in section for s in case["sections"] for section in sections)
        ok = status == case["expect"] and (status != "answered" or cited)
        rows.append(dict(case, status=status, ok=ok, sections=sections,
                         response=" ".join((result.get("response") or "").split())))
        print(f"{'✓' if ok else '✗'} {case['id']} {status:22} {case['question']}", flush=True)

    by_group: dict[str, list[bool]] = defaultdict(list)
    for row in rows:
        by_group[row["id"][0]].append(row["ok"])
    total = sum(r["ok"] for r in rows)
    lines = [
        "# Chat đầu-cuối trên tài liệu thật", "",
        f"Embedding `{settings.operational_embedding_name}` · LLM `{settings.model_small}` · ngưỡng "
        f"{settings.rag_similarity_threshold} · {len(chunks)} chunk. **Đúng {total}/{len(rows)}.**", "",
        "| Nhóm | Đúng |", "| --- | --- |",
        *[f"| {GROUPS[g]} ({g}) | {sum(v)}/{len(v)} |" for g, v in by_group.items()],
        "", "| Câu | Mong đợi | Thực tế | Mục trích | Câu hỏi | Trả lời (rút gọn) |", "| --- | --- | --- | --- | --- | --- |",
        *[f"| {'✓' if r['ok'] else '✗'} {r['id']} | {r['expect']} | {r['status']} | {'; '.join(r['sections'])} | "
          f"{r['question']} | {r['response'][:160]} |" for r in rows],
    ]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nĐúng {total}/{len(rows)} → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    asyncio.run(main())
