"""Embedding stage of the data pipeline: model routing, validation and cached vectors.

Pure w.r.t. the database — no AsyncSession, no repositories. Both knowledge stores
(operational `doc_chunks` and research/simulation collections) share this stage.
DB orchestration lives in `knowledge.ingest` / `knowledge.research`.
"""

import json
import math
import sqlite3
from pathlib import Path

from backend.config import get_settings
from backend.services.pipeline.chunk import digest

DEFAULT_CACHE = Path("data/rag-cache/embeddings.sqlite3")
WARNING = "Tài liệu nghiên cứu/mô phỏng; chưa là chính sách tại đơn vị triển khai."


def default_model() -> str:
    settings = get_settings()
    return settings.research_embedding_model or settings.embedding_model


# Ngưỡng cosine tối thiểu của kho nghiên cứu cho OpenAI text-embedding-3-*.
MIN_SIMILARITY = 0.35


def dimensions(model: str) -> int:
    """Chỉ dùng embedding OpenAI (model cục bộ đã gỡ): số chiều lấy từ cấu hình."""
    if model.startswith("local:"):
        raise ValueError("Model embedding cục bộ đã gỡ; dùng text-embedding-3-small (EMBEDDING_MODEL)")
    return get_settings().embedding_dimensions


def chunk_embedding_text(title: str, section: str, content: str) -> str:
    """Câu đưa vào embedding cho một chunk kho tri thức: tên tài liệu + tên mục + nội dung. Tên mục giúp
    câu hỏi "điều dưỡng mới có trực đêm không" khớp mục "Ca trực…" dù đoạn văn không lặp lại cụm đó;
    số trang không vào (nhiễu), chỉ để trích dẫn. Ingest và script thử RAG dùng chung để đo đúng thứ chạy thật."""
    return "\n".join(filter(None, [title.strip(), section[:150], content]))


def validate_vector(vector, dimension: int | None = None) -> list[float]:
    dimension = dimension or get_settings().embedding_dimensions
    if len(vector) != dimension or not all(math.isfinite(float(x)) for x in vector):
        raise ValueError(f"Embedding must contain {dimension} finite values")
    if not any(float(x) != 0 for x in vector):
        raise ValueError("Zero embeddings are not allowed")
    return [float(x) for x in vector]


def provider(model: str):
    dimensions(model)  # chặn sớm cấu hình "local:…" còn sót trong .env
    from langchain_openai import OpenAIEmbeddings

    settings = get_settings()
    if not settings.openai_api_key:
        raise ValueError("OPENAI_API_KEY is required for OpenAI embeddings")
    return OpenAIEmbeddings(
        model=model,
        dimensions=settings.embedding_dimensions,
        api_key=settings.openai_api_key,
        chunk_size=64,
        max_retries=1,
        request_timeout=60,
    )


async def embed_cached(texts: list[str], model: str, cache: Path, embedder=None) -> list[list[float]]:
    """Vectors for `texts`, cached in SQLite by (model, dimensions, text); only misses are embedded."""
    cache.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(cache) as db:
        db.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        dimension = dimensions(model)
        keys = [digest([model, dimension, value]) for value in texts]
        values, missing = {}, {}
        for key, value in zip(keys, texts, strict=True):
            row = db.execute("SELECT value FROM vectors WHERE key=?", (key,)).fetchone()
            if row:
                values[key] = validate_vector(json.loads(row[0]), dimension)
            else:
                missing[key] = value
        if missing:
            embedder = embedder or provider(model)
            items = list(missing.items())
            for start in range(0, len(items), 64):
                batch = items[start : start + 64]
                vectors = await embedder.aembed_documents([value for _, value in batch])
                if len(vectors) != len(batch):
                    raise ValueError("Embedding response count mismatch")
                for (key, _), vector in zip(batch, vectors, strict=True):
                    values[key] = validate_vector(vector, dimension)
                    db.execute("INSERT OR REPLACE INTO vectors VALUES (?, ?)", (key, json.dumps(values[key])))
                db.commit()
        return [values[key] for key in keys]
