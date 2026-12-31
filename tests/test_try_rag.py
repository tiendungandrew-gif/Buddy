"""Script thử RAG trên .chunks.json: tên tài liệu, câu embedding giống ingest, xếp hạng cosine."""

import json

import numpy as np
from scripts.try_rag import load_chunks, rank

from backend.services.pipeline.embed import chunk_embedding_text


def test_document_title_comes_from_the_root_section_or_the_file(tmp_path):
    with_title = tmp_path / "v03.chunks.json"
    with_title.write_text(json.dumps({"source": "v03.pdf", "chunks": [
        {"section": "Lộ trình hội nhập", "pages": "tr. 1", "content": "a"},
        {"section": "Ca trực", "pages": "tr. 2", "content": "b"},
    ]}), encoding="utf-8")
    plain = tmp_path / "ghi-chu.chunks.json"
    plain.write_text(json.dumps({"source": "ghi-chu.txt", "chunks": [{"section": "", "pages": "", "content": "c"}]}))
    chunks = load_chunks([str(with_title), str(plain)])
    assert [c["title"] for c in chunks] == ["Lộ trình hội nhập", "Lộ trình hội nhập", "ghi-chu"]
    assert load_chunks([str(plain)], title="Sổ tay")[0]["title"] == "Sổ tay"


def test_embedding_text_matches_ingest_and_skips_empty_parts():
    assert chunk_embedding_text(" Nội quy ", "Ca trực", "Không trực đêm.") == "Nội quy\nCa trực\nKhông trực đêm."
    assert chunk_embedding_text("Nội quy", "", "Không trực đêm.") == "Nội quy\nKhông trực đêm."


def test_rank_orders_by_cosine_even_for_unnormalized_vectors():
    vectors = np.array([[1.0, 0.0], [3.0, 3.0], [0.0, 2.0]])
    ranked = rank(np.array([0.0, 1.0]), vectors, top_k=2)
    assert [i for i, _ in ranked] == [2, 1]
    assert ranked[0][1] == 1.0 and abs(ranked[1][1] - 0.7071) < 1e-3
