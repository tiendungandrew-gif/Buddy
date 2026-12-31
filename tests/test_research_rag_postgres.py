"""Opt-in real PostgreSQL storage tests; fake vectors, no embedding or LLM calls.

Set P145_TEST_DATABASE_URL to a disposable database at `alembic upgrade head`. Each run owns a
random collection and removes only that collection afterwards.
"""

import asyncio
import copy
import json
import os
import sys
from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.services.knowledge.research import ingest, retrieve
from backend.services.pipeline.chunk import prepare

from .test_research_rag import RESEARCH_RECORD, SIMULATION_RECORDS, CountingEmbedder


class StorageEmbedder(CountingEmbedder):
    async def aembed_query(self, query):
        return [1.0] + [0.0] * 1535


def test_postgres_ingestion_retrieval_boundaries(tmp_path):
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    research_path = tmp_path / "research.jsonl"
    research_path.write_text(
        "\n".join(
            json.dumps(
                {**RESEARCH_RECORD, "id": f"HC-TEST-{i}", "content": f"{RESEARCH_RECORD['content']} ({i})"},
                ensure_ascii=False,
            )
            for i in range(3)
        ),
        encoding="utf-8",
    )
    simulation_path = tmp_path / "simulation.jsonl"
    simulation_path.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in SIMULATION_RECORDS), encoding="utf-8"
    )

    async def exercise():
        engine = create_async_engine(url)
        sessions = async_sessionmaker(engine)
        collection = "test-" + uuid4().hex
        embedder = StorageEmbedder()
        cache = tmp_path / "vectors.sqlite3"
        research, simulation = prepare(research_path, "research"), prepare(simulation_path, "simulation")

        async def index(prepared, model="fake-storage-only", client=embedder):
            async with sessions() as session:
                return await ingest(session, prepared, collection, model, cache, client)

        async def search(query="sinh viên", **kwargs):
            context = dict(
                namespace="simulation",
                collection=collection,
                organization="TEST",
                audience="student",
                as_of=date(2026, 9, 30),
                model="fake-storage-only",
                embedder=embedder,
                top_k=20,
            )
            context.update(kwargs)
            async with sessions() as session:
                return await retrieve(session, query, **context)

        try:
            # Full-snapshot import, stable IDs, no repeated embedding cost.
            assert (await index(research))["status"] == "indexed"
            calls = embedder.calls
            assert (await index(research))["status"] == "unchanged" and embedder.calls == calls
            assert (await index(simulation))["chunks"] == 3

            student = (await search())["retrieved_chunks"]
            assert student
            assert all(
                c["metadata"]["organization"] == "TEST" and "student" in c["metadata"]["audience"] for c in student
            )
            assert {c["record_id"] for c in student} == {"SIM-START"}
            assert (await search(organization="UNKNOWN"))["retrieved_chunks"] == []
            assert (await search(as_of=date(2000, 1, 1)))["retrieved_chunks"] == []
            with pytest.raises(ValueError, match="model mismatch"):
                await search(model="wrong-model")

            # Topic whitelist filters before ranking.
            employee = dict(audience="employee")
            assert "SIM-LEAVE" in {c["record_id"] for c in (await search("xin nghỉ", **employee))["retrieved_chunks"]}
            plan_only = (await search("xin nghỉ", **employee, topic_keys=["onboarding"]))["retrieved_chunks"]
            assert plan_only and {c["record_id"] for c in plan_only} == {"SIM-START"}

            # Effective date: an active chunk that starts 2026-11-01 is invisible before that day.
            assert "SIM-FUTURE" not in {c["record_id"] for c in (await search(**employee))["retrieved_chunks"]}
            later = (await search(**employee, as_of=date(2026, 11, 1)))["retrieved_chunks"]
            assert "SIM-FUTURE" in {c["record_id"] for c in later}

            # Research namespace: no effective-date filter, source filter, citations say "unverified date".
            args = dict(namespace="research", organization="Bệnh viện thử", audience="employee")
            ref = (await search(**args, source_id="TEST"))["retrieved_chunks"]
            assert ref and all(c["citation"]["effective_from"] is None for c in ref)
            assert (await search(**args, source_id="OTHER"))["retrieved_chunks"] == []

            # Scope lists: OR within a field, AND across fields; a missing profile fails closed.
            scoped = copy.deepcopy(research)
            for c in scoped["chunks"]:
                c["metadata"]["scope"] = {"department": ["NOI", "NGOAI"], "branch": ["A"]}
            await index(scoped)
            assert (await search(**args))["retrieved_chunks"] == []
            assert (await search(**args, profile={"department": ["NOI"], "branch": ["A"]}))["retrieved_chunks"]
            assert (await search(**args, profile={"department": ["NOI"], "branch": ["B"]}))["retrieved_chunks"] == []

            # A failing provider cannot replace the existing snapshot.
            class BrokenEmbedder:
                async def aembed_documents(self, texts):
                    raise RuntimeError("simulated provider outage")

            with pytest.raises(RuntimeError):
                await index(research, model="broken-model", client=BrokenEmbedder())
            assert (await index(scoped))["status"] == "unchanged"

            # Replacing a collection removes obsolete chunks.
            reduced = copy.deepcopy(research)
            reduced["chunks"] = reduced["chunks"][:1]
            await index(reduced)
            async with sessions() as session:
                count = (
                    await session.execute(
                        text("SELECT count(*) FROM research_rag_chunks WHERE namespace='research' AND collection=:c"),
                        {"c": collection},
                    )
                ).scalar_one()
            assert count == 1
        finally:
            async with engine.begin() as connection:
                await connection.execute(text("DELETE FROM research_rag_chunks WHERE collection=:c"), {"c": collection})
                await connection.execute(
                    text("DELETE FROM research_rag_collections WHERE collection=:c"), {"c": collection}
                )
            await engine.dispose()

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None) as runner:
        runner.run(exercise())
