"""Gộp RRF + rerank từ vựng cho retrieval chat: không thêm dependency, không gọi mạng.

Vector cosine thua ở 3 chỗ: từ đồng nghĩa, câu ngắn vs chunk dài, không dấu.
Rerank từ vựng cộng điểm khi chunk chứa nguyên cụm/từ của câu hỏi — đúng bệnh
“thủ tục này là gì / nội quy là gì” lúc trúng lúc trượt.
"""

import re

from backend.security import fold


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9à-ỹđ_]+", fold(text or "")) if t]


def lexical_score(query: str, keywords: list[str], content: str, title: str = "") -> float:
    """Điểm 0..1: khớp từ khóa + thưởng cụm nguyên văn trong chunk/title."""
    q_fold = fold(query or "")
    c_fold = fold(content or "")
    t_fold = fold(title or "")
    if not q_fold or not c_fold:
        return 0.0
    keys = [fold(k) for k in (keywords or []) if k and fold(k)]
    if not keys:
        keys = [t for t in _tokens(query) if len(t) >= 2][:8]
    if not keys:
        return 0.0
    hits = sum(1 for k in keys if k in c_fold or k in t_fold)
    base = hits / len(keys)
    # Thưởng cụm dài khớp nguyên văn (vd “nghỉ hàng năm” trong chunk).
    phrase_bonus = 0.0
    for n in (3, 2):
        qgrams = [" ".join(_tokens(query)[i:i + n]) for i in range(max(0, len(_tokens(query)) - n + 1))]
        for gram in qgrams:
            if len(gram) >= 4 and (gram in c_fold or gram in t_fold):
                phrase_bonus = 0.25 if n == 3 else max(phrase_bonus, 0.15)
                break
        if phrase_bonus >= 0.25:
            break
    return min(1.0, base * 0.75 + phrase_bonus)


def rrf_fuse(ranked_lists: list[list[dict]], k: int = 60) -> list[dict]:
    """Gộp nhiều bảng xếp hạng vector (mỗi biến thể query một bảng) theo RRF.

    Định danh chunk bằng (document_id, chunk_id). Giữ similarity cao nhất để xét ngưỡng.
    """
    scores: dict[tuple[str, int], float] = {}
    best: dict[tuple[str, int], dict] = {}
    for ranked in ranked_lists:
        for rank, chunk in enumerate(ranked, start=1):
            key = (str(chunk.get("document_id")), int(chunk.get("chunk_id", -1)))
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
            prev = best.get(key)
            cur_sim = float(chunk.get("similarity") or 0.0)
            if prev is None or cur_sim > float(prev.get("similarity") or 0.0):
                best[key] = chunk
    fused = [dict(chunk, rrf_score=scores[key]) for key, chunk in best.items()]
    fused.sort(key=lambda c: (-c["rrf_score"], -(float(c.get("similarity") or 0.0))))
    return fused


def rerank_chunks(
    chunks: list[dict], *, query: str, keywords: list[str], alpha: float = 0.7
) -> list[dict]:
    """Trộn cosine (alpha) + từ vựng (1-alpha), giữ thứ tự ổn định để test được."""
    out: list[dict] = []
    for chunk in chunks:
        sim = float(chunk.get("similarity") or 0.0)
        lex = lexical_score(query, keywords, str(chunk.get("content", "")), str(chunk.get("title", "")))
        combined = alpha * sim + (1.0 - alpha) * lex
        out.append(dict(chunk, lexical_score=lex, combined_score=combined))
    out.sort(key=lambda c: (-c["combined_score"], -(float(c.get("similarity") or 0.0))))
    return out
