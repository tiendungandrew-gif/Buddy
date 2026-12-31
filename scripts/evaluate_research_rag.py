"""Retrieval recall@3 on a supplied simulation corpus with the real embedding model.

`python -m scripts.evaluate_research_rag` — needs PostgreSQL at `alembic upgrade head` and the
configured embedding model (RESEARCH_EMBEDDING_MODEL). Judges retrieval only, not LLM answers.
Collection `eval-simulation` is a full snapshot managed only by this script.
"""

import argparse
import asyncio
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from scripts.research_rag import ROOT

from backend.db import Session, engine
from backend.services.pipeline.chunk import prepare
from backend.services.knowledge.research import DEFAULT_CACHE, default_model, dimensions, ingest, retrieve

REPORT = ROOT / "eval/results/research_rag_retrieval.json"


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


async def evaluate(args) -> int:
    model = default_model()
    report = dict(
        run_at=datetime.now(UTC).isoformat(),
        embedding_model=model,
        embedding_dimensions=dimensions(model),
        llm_answers_evaluated=False,
        imports=[],
        results=[],
    )
    try:
        prepared = prepare(args.input, "simulation", model=model)
        for _ in range(2):
            async with Session() as session:
                outcome = await ingest(session, prepared, "eval-simulation", model, ROOT / DEFAULT_CACHE)
            report["imports"].append(outcome)
        assert outcome["status"] == "unchanged", "second import of the same snapshot must be a no-op"
        profiles = {p["id"]: p for p in json.loads(args.profiles.read_text(encoding="utf-8"))}
        for row in read_jsonl(args.golden):
            if row["kind"] != "rag" or not row.get("expected_document_ids"):
                continue
            profile = profiles[row["profile_id"]]
            async with Session() as session:
                result = await retrieve(
                    session,
                    row["question"],
                    namespace="simulation",
                    collection="eval-simulation",
                    organization=profile["organization"],
                    audience=profile["role"],
                    profile={"department": [profile["department"]]},
                    as_of=date.fromisoformat(row["as_of"]),
                    top_k=3,
                    model=model,
                )
            ids = [c["record_id"] for c in result["retrieved_chunks"]]
            expected = set(row["expected_document_ids"])
            report["results"].append(
                dict(
                    id=row["id"],
                    expected=sorted(expected),
                    retrieved=ids,
                    recall_at_3=len(expected & set(ids)) / len(expected),
                )
            )
        report["status"] = "completed"
        report["mean_recall_at_3"] = sum(r["recall_at_3"] for r in report["results"]) / len(report["results"])
        report["limits"] = [
            "Small fictional set written by the corpus author; not independent user validation.",
            "Retrieval only: no LLM factuality or plan-quality judgement.",
        ]
    except Exception as exc:
        report.update(
            status="blocked",
            error_type=type(exc).__name__,
            detail=str(exc) if isinstance(exc, (ValueError, AssertionError)) else "raw error suppressed",
        )
    finally:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        await engine.dispose()
    print(
        json.dumps(
            {k: report.get(k) for k in ("status", "mean_recall_at_3", "detail")}
            | {"cases": len(report["results"]), "report": str(REPORT)},
            ensure_ascii=False,
        )
    )
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Corpus JSONL do người chạy cung cấp")
    parser.add_argument("--profiles", type=Path, required=True, help="Hồ sơ thử nghiệm JSON")
    parser.add_argument("--golden", type=Path, required=True, help="Ca đánh giá JSONL")
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    raise SystemExit(asyncio.run(evaluate(parser.parse_args())))
