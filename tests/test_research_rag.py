"""Research/simulation RAG pipeline without a database (ported from origin/truongan)."""

import json
import socket

import pytest

from backend.services.knowledge.research import embed_cached, validate_collection, validate_vector
from backend.services.pipeline import chunk as corpus
from backend.services.pipeline.chunk import prepare, split_text, token_count

# One reviewed paraphrase in the shape of filtered-healthcare/research_chunks.jsonl (not ported yet).
RESEARCH_RECORD = {
    "id": "HC-TEST-01",
    "document_id": "SOURCE-TEST",
    "source_id": "TEST",
    "title": "Sổ tay thử nghiệm",
    "section": "Thẻ nhân viên",
    "source_uri": "https://example.org/so-tay",
    "source_organization": "Bệnh viện thử",
    "content": "Theo sổ tay thử nghiệm, thẻ mất cần báo phòng tổ chức để cấp lại.",
    "topic_key": "identity-badge",
    "audience": ["employee"],
    "scope": {},
    "status": "staging",
    "effective_from": None,
    "effective_to": None,
    "synthetic": False,
    "content_kind": "reviewed_paraphrase",
    "research_enabled": True,
    "operational_enabled": False,
    "example_question": "Mất thẻ báo ai?",
}

SIMULATION_RECORDS = [
    {**RESEARCH_RECORD, "id": "SIM-START", "document_id": "SIM-START", "title": "Ngày đầu",
     "content": "Ngày đầu nhân viên gặp HR.", "source_uri": "simulation://test/start",
     "organization": "TEST", "audience": ["employee", "student"], "topic_key": "onboarding",
     "status": "active", "synthetic": True, "trusted": True, "approved_by": "tester",
     "effective_from": "2026-01-01"},
    {**RESEARCH_RECORD, "id": "SIM-LEAVE", "document_id": "SIM-LEAVE", "title": "Xin nghỉ",
     "content": "Nhân viên xin nghỉ qua HR.", "source_uri": "simulation://test/leave",
     "organization": "TEST", "audience": ["employee"], "topic_key": "leave",
     "status": "active", "synthetic": True, "trusted": True, "approved_by": "tester",
     "effective_from": "2026-01-01"},
    {**RESEARCH_RECORD, "id": "SIM-FUTURE", "document_id": "SIM-FUTURE", "title": "Bản sau",
     "content": "Quy trình bắt đầu tháng 11.", "source_uri": "simulation://test/future",
     "organization": "TEST", "audience": ["employee"], "topic_key": "onboarding",
     "status": "active", "synthetic": True, "trusted": True, "approved_by": "tester",
     "effective_from": "2026-11-01"},
    {**RESEARCH_RECORD, "id": "SIM-DRAFT", "document_id": "SIM-DRAFT", "title": "Dự thảo",
     "content": "Dự thảo không được nạp.", "source_uri": "simulation://test/draft",
     "organization": "TEST", "audience": ["employee"], "topic_key": "onboarding",
     "status": "staging", "synthetic": True, "trusted": True, "approved_by": "tester",
     "effective_from": "2026-01-01"},
]


@pytest.fixture
def research(tmp_path):
    path = tmp_path / "research.jsonl"
    path.write_text(json.dumps(RESEARCH_RECORD, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def simulation(tmp_path):
    path = tmp_path / "simulation.jsonl"
    path.write_text("\n".join(json.dumps(record, ensure_ascii=False) for record in SIMULATION_RECORDS), encoding="utf-8")
    return path


def test_importing_the_corpus_module_does_not_load_the_tokenizer():
    corpus._encoding.cache_clear()
    import importlib

    importlib.reload(corpus)
    assert corpus._encoding.cache_info().currsize == 0  # loaded lazily, on first count


def test_unicode_chunk_budget_and_progress():
    value = ("Sinh viên thực tập cần xác nhận người hướng dẫn. 🩺\n\n" * 100).strip()
    chunks = split_text(value, 60, 10)
    assert len(chunks) > 10
    assert all(token_count(c) <= 60 and "�" not in c for c in chunks)
    assert chunks == split_text(value, 60, 10)
    simple = "ẫệộ🩺" * 100
    assert "".join(split_text(simple, 30, 0)) == simple


@pytest.mark.parametrize(("window", "overlap"), [(0, 0), (30, 15), (30, -1)])
def test_bad_chunk_limits(window, overlap):
    with pytest.raises(ValueError):
        split_text("test", window, overlap)


def test_research_preparation_is_deterministic_and_citable(research):
    result = prepare(research, "research")
    assert result == prepare(research, "research")
    [chunk] = result["chunks"]
    assert chunk["metadata"]["organization"] == "Bệnh viện thử" and chunk["metadata"]["effective_from"] is None
    assert not chunk["metadata"]["operational_enabled"] and "example_question" not in chunk["metadata"]


def test_simulation_excludes_drafts(simulation):
    result = prepare(simulation, "simulation")
    assert {r["record_id"] for r in result["excluded"]} == {"SIM-DRAFT"}
    assert len(result["chunks"]) == 3
    assert all(c["metadata"]["synthetic"] is True for c in result["chunks"])


def test_cross_namespace_rejected(research, simulation):
    with pytest.raises(ValueError, match="No eligible"):
        prepare(research, "simulation")
    with pytest.raises(ValueError, match="No eligible"):
        prepare(simulation, "research")


def test_raw_candidates_and_duplicate_ids_rejected(tmp_path, research):
    path = tmp_path / "input.jsonl"
    path.write_text(json.dumps({"id": "CAND-1", "excerpt": "unreviewed"}), encoding="utf-8")
    with pytest.raises(ValueError, match="missing"):
        prepare(path, "research")
    line = research.read_text(encoding="utf-8")
    path.write_text(line + "\n" + line, encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        prepare(path, "research")


@pytest.mark.parametrize("vector", [[0.0] * 1536, [1.0] * 5, [float("nan")] * 1536, [float("inf")] * 1536])
def test_invalid_vectors(vector):
    with pytest.raises(ValueError):
        validate_vector(vector, 1536)


class CountingEmbedder:
    def __init__(self):
        self.calls = 0

    async def aembed_documents(self, texts):
        self.calls += 1
        return [[1.0] + [0.0] * 1535 for _ in texts]


@pytest.mark.asyncio
async def test_cache_deduplication_and_model_separation(tmp_path, monkeypatch):
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("network"))
    embedder = CountingEmbedder()
    cache = tmp_path / "cache.sqlite3"
    first = await embed_cached(["nurse", "nurse", "student"], "model-a", cache, embedder)
    assert embedder.calls == 1 and len(first) == 3
    assert first == await embed_cached(["nurse", "nurse", "student"], "model-a", cache, embedder)
    assert embedder.calls == 1
    await embed_cached(["nurse"], "model-b", cache, embedder)
    assert embedder.calls == 2


@pytest.mark.parametrize(
    ("namespace", "collection"), [("operational", "demo"), ("research", "../demo"), ("research", "")]
)
def test_collection_validation(namespace, collection):
    with pytest.raises(ValueError):
        validate_collection(namespace, collection)
