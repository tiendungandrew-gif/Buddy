"""Thử embedding + truy xuất trên chunk do `pdf_to_markdown.py --chunks` xuất ra — không ghi DB.

    .venv/bin/python scripts/try_rag.py out/v03.chunks.json [out/c02.chunks.json ...] [-q "câu hỏi"] [-k 5]

Embed từng chunk đúng như lúc nhập kho (tên tài liệu + mục + nội dung, model của OPERATIONAL/EMBEDDING_MODEL),
vector cache ở data/rag-cache nên chạy lại không trả phí lần hai. Không có -q thì hỏi liên tục, Enter trống
để thoát. Chỉ đo truy xuất vector (cosine) — chat thật còn viết lại câu hỏi, rerank từ vựng và lọc theo
phạm vi/hiệu lực, nên đây là phần lõi để soi chunk, chưa phải kết quả cuối của chat.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from backend.config import get_settings  # noqa: E402
from backend.services.pipeline.embed import DEFAULT_CACHE, chunk_embedding_text, embed_cached, provider  # noqa: E402


def load_chunks(paths: list[str], title: str | None = None) -> list[dict]:
    """Chunk của mọi tệp, kèm tên tài liệu: lấy mục gốc của chunk đầu (tên tài liệu như form xem trước
    điền sẵn), không có thì tên tệp. `title` ghi đè khi muốn thử đúng tên HR sẽ nhập."""
    chunks = []
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        items = data["chunks"]
        root = items[0]["section"].split(" > ")[0] if items and items[0]["section"] else ""
        document = title or root or Path(data["source"]).stem
        chunks += [{**chunk, "source": data["source"], "title": document} for chunk in items]
    return chunks


def rank(query: np.ndarray, vectors: np.ndarray, top_k: int) -> list[tuple[int, float]]:
    """(vị trí chunk, cosine) cao nhất trước."""
    scores = (vectors / np.linalg.norm(vectors, axis=1, keepdims=True)) @ (query / np.linalg.norm(query))
    return [(int(i), float(scores[i])) for i in np.argsort(-scores)[:top_k]]


async def main() -> None:
    parser = argparse.ArgumentParser(description="Thử truy xuất trên tệp .chunks.json")
    parser.add_argument("chunks", nargs="+", help="Tệp .chunks.json từ pdf_to_markdown.py --chunks")
    parser.add_argument("-q", "--question", action="append", help="Câu hỏi (lặp lại được); bỏ trống để hỏi liên tục")
    parser.add_argument("-k", "--top-k", type=int, default=get_settings().retrieval_top_k)
    parser.add_argument("--title", help="Tên tài liệu dùng trong câu embedding (mặc định: mục gốc của tài liệu)")
    parser.add_argument("--width", type=int, default=220, help="Số ký tự nội dung in cho mỗi chunk")
    args = parser.parse_args()

    settings = get_settings()
    model, threshold = settings.operational_embedding_name, settings.rag_similarity_threshold
    chunks = load_chunks(args.chunks, args.title)
    texts = [chunk_embedding_text(c["title"], c["section"], c["content"]) for c in chunks]
    vectors = np.asarray(await embed_cached(texts, model, ROOT / DEFAULT_CACHE))
    embedder = provider(model)
    print(f"{len(chunks)} chunk · model {model} · ✓ = đạt ngưỡng chat {threshold}")

    def ask():
        while True:
            try:
                question = input("\nHỏi (Enter trống để thoát): ").strip()
            except EOFError:
                return
            if not question:
                return
            yield question

    for question in args.question or ask():
        query = np.asarray(await embedder.aembed_query(question))
        print(f"\n? {question}")
        for position, (index, score) in enumerate(rank(query, vectors, args.top_k), 1):
            chunk = chunks[index]
            mark = "✓" if score >= threshold else "·"
            print(f"{position}. {mark} {score:.3f}  [{chunk['source']} · {chunk['section']} · {chunk['pages']}]")
            print("      " + " ".join(chunk["content"].split())[: args.width])


if __name__ == "__main__":
    asyncio.run(main())
