"""Research/simulation RAG CLI: `python -m scripts.research_rag <migrate|prepare|ingest|query>`.

See docs/research-rag.md. `query` returns evidence only (no LLM answer).
"""

import argparse
import asyncio
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from backend.db import Session, engine  # noqa: E402
from backend.services.pipeline.chunk import prepare  # noqa: E402
from backend.services.knowledge.research import DEFAULT_CACHE, default_model, ingest, retrieve  # noqa: E402


async def run(args) -> dict:
    if args.command == "migrate":
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True)
        return dict(status="migrated")
    if args.command == "prepare":
        prepared = prepare(args.input, args.namespace, args.chunk_tokens, args.overlap, args.model)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(prepared, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return dict(
            status="prepared",
            input_records=prepared["input_records"],
            chunks=len(prepared["chunks"]),
            excluded=prepared["excluded"],
            output=str(args.output),
        )
    async with Session() as session:
        if args.command == "ingest":
            prepared = prepare(args.input, args.namespace, args.chunk_tokens, args.overlap, args.model)
            return await ingest(session, prepared, args.collection, args.model, ROOT / DEFAULT_CACHE)
        return await retrieve(
            session,
            args.query,
            namespace=args.namespace,
            collection=args.collection,
            organization=args.organization,
            audience=args.audience,
            source_id=args.source_id,
            as_of=args.as_of,
            top_k=args.top_k,
            min_similarity=args.min_similarity,
            model=args.model,
            profile=json.loads(args.profile),
            topic_keys=args.topics.split(",") if args.topics else None,
        )


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    for command in ("prepare", "ingest", "query"):
        s = sub.add_parser(command)
        s.add_argument("--namespace", required=True, choices=["research", "simulation"])
        s.add_argument("--model", default=default_model())
        if command != "prepare":
            s.add_argument("--collection", required=True)
        if command != "query":
            s.add_argument("--input", type=Path, required=True)
            s.add_argument("--chunk-tokens", type=int, default=400)
            s.add_argument("--overlap", type=int, default=60)
        if command == "prepare":
            s.add_argument("--output", type=Path, default=ROOT / "data/rag-cache/prepared.json")
        if command == "query":
            s.add_argument("query")
            s.add_argument("--organization", required=True)
            s.add_argument("--audience", required=True)
            s.add_argument("--source-id")
            s.add_argument("--topics", help="Danh sách topic_key, phân cách bằng dấu phẩy")
            s.add_argument("--profile", default="{}", help='JSON scope, VD {"department":["NOI"]}')
            s.add_argument("--as-of", type=date.fromisoformat, default=date.today())
            s.add_argument("--top-k", type=int, default=5)
            s.add_argument("--min-similarity", type=float)  # mặc định theo model
    return p


async def main() -> None:
    try:
        print(json.dumps(await run(parser().parse_args()), ensure_ascii=False, indent=2, default=str))
    except Exception as exc:
        # Provider errors may echo credential fragments: only ValueError text is shown.
        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "detail": str(exc)
                    if isinstance(exc, ValueError)
                    else "Kiểm tra DATABASE_URL, model embedding (RESEARCH_EMBEDDING_MODEL) và kết nối.",
                },
                ensure_ascii=False,
            )
        )
        raise SystemExit(1) from None
    finally:
        await engine.dispose()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
