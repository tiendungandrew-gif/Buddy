"""Mandatory requirement sets from the source documents: `python -m scripts.extract_requirements`.

Two steps on purpose, with a person in between:

    extract  tài liệu gốc -> LLM -> kiểm câu trích -> file JSON (xem và sửa được)
    load     file JSON đã duyệt -> requirement_sets + requirement_items (phiên bản mới)

`extract` never touches the database. The requirement set is the floor that `plan_draft` holds
the planning agent to, so nothing may put a requirement there without a person reading it.
"""

import argparse
import asyncio
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from backend.db import Session, engine, unit_of_work  # noqa: E402
from backend.repositories import knowledge as knowledge_repo  # noqa: E402
from backend.repositories import requirements as repo  # noqa: E402
from backend.services.pipeline.chunk import prepare  # noqa: E402
from backend.services.shared.llm import get_llm  # noqa: E402
from backend.services.shared.llm import structured as structured_output  # noqa: E402
from backend.services.plans.extract import (  # noqa: E402
    EXTRACT_PROMPT,
    Document,
    ExtractedRequirement,
    ExtractedSet,
    documents_payload,
    validate,
)

DEFAULT_OUT = ROOT / "db/requirements"


def _input_label(args) -> str:
    if args.source == "db":
        return "documents/doc_chunks"
    return str(args.input.relative_to(ROOT) if args.input.is_relative_to(ROOT) else args.input)


def documents_from_file(
    path: Path, *, organization: str, audience: list[str], topics: list[str] | None, as_of: date
) -> list[Document]:
    """Whole documents the extractor may read. Eligibility is `corpus.prepare`'s, not a second copy.

    Several audiences means the document must apply to every one of them, which is how the
    shared default set is built: only what holds for all roles.
    """
    prepared = prepare(path, "simulation")
    allowed = {chunk["metadata"]["document_id"] for chunk in prepared["chunks"]}
    documents, iso = [], as_of.isoformat()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record["document_id"] not in allowed or record.get("organization") != organization:
            continue
        if not set(audience) <= set(record.get("audience") or []):
            continue
        if topics and record.get("topic_key") not in topics:
            continue
        if (record.get("effective_from") or iso) > iso:
            continue
        if record.get("effective_to") and record["effective_to"] < iso:
            continue
        documents.append(
            Document(
                document_id=record["document_id"],
                title=record["title"],
                content=record["content"],
                topic_key=record.get("topic_key"),
            )
        )
    return documents


async def documents_from_store(
    *, topics: list[str] | None, department: str | None, position: str | None, as_of: date
) -> list[Document]:
    """The documents HR uploaded: `documents` + `doc_chunks`, status active and in date.

    The knowledge-base ingest flow owns those rows; this only reads them, so a requirement set can
    be re-extracted the moment HR publishes a new regulation. Scope is matched on the two keys the
    hiring roster carries: position and department. A document that names neither applies to all.
    """
    scope = {key: [value] for key, value in (("position", position), ("department", department)) if value}
    async with Session() as session:
        rows = await knowledge_repo.list_active_documents(
            session, topic_keys=topics, scope=scope, as_of=as_of.isoformat()
        )
    return [
        Document(
            document_id=row["document_id"],
            title=row["title"],
            content=row["content"],
            topic_key=row["topic_key"],
        )
        for row in rows
    ]


async def extract(args) -> dict:
    audiences = [a.strip() for a in args.audience.split(",") if a.strip()]
    topics = args.topics.split(",") if args.topics else None
    if args.source == "db":
        documents = await documents_from_store(
            topics=topics, department=args.department, position=args.position, as_of=args.as_of
        )
    else:
        if args.input is None:
            return {"status": "no_input", "hint": "--source file cần --input trỏ tới corpus JSONL"}
        if not args.organization:
            return {"status": "no_input", "hint": "--source file cần --organization của corpus JSONL"}
        documents = documents_from_file(
            args.input,
            organization=args.organization,
            audience=audiences,
            topics=topics,
            as_of=args.as_of,
        )
    if not documents:
        hint = (
            "kho tri thức chưa có tài liệu active nào khớp — kiểm --topics, --department, --as-of"
            if args.source == "db"
            else "kiểm --organization, --audience, --topics và --as-of"
        )
        return {"status": "no_documents", "source": args.source, "hint": hint}
    payload = {
        "vi_tri": args.position,
        "phong_ban": args.department,
        "loai_hd": args.contract_type,
        "tai_lieu": documents_payload(documents),
    }
    model = structured_output(get_llm("large"), ExtractedSet)
    extracted = await model.ainvoke(
        [
            {"role": "system", "content": EXTRACT_PROMPT},
            {"role": "user", "content": "DỮ LIỆU (JSON):\n" + json.dumps(payload, ensure_ascii=False)},
        ]
    )
    result = validate(extracted, documents)
    out = args.output or DEFAULT_OUT / f"{'-'.join(audiences)}.json"
    if out.exists() and not args.force:
        existing = json.loads(out.read_text(encoding="utf-8"))
        if existing.get("reviewed_by"):
            return {
                "status": "would_overwrite_reviewed",
                "output": str(out),
                "reviewed_by": existing["reviewed_by"],
                "hint": "bản này đã có người duyệt; dùng --output file khác, hoặc --force nếu cố ý ghi đè",
            }
    out.parent.mkdir(parents=True, exist_ok=True)
    reviewed = {
        "name": args.name,
        "position": args.position,
        "department": args.department,
        "contract_type": args.contract_type,
        "source": {
            "kind": args.source,
            "input": _input_label(args),
            # `--source db` lọc theo scope.position/department, không theo tổ chức hay audience.
            "organization": args.organization if args.source == "file" else None,
            "audience": audiences if args.source == "file" else None,
            "department": args.department,
            "position": args.position,
            "topics": sorted({d.topic_key for d in documents if d.topic_key}),
            "as_of": args.as_of.isoformat(),
            "documents": [d.document_id for d in documents],
        },
        "reviewed_by": None,  # người duyệt điền tên mình vào đây trước khi load
        "items": result.accepted,
        "rejected": result.rejected,
    }
    out.write_text(json.dumps(reviewed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "status": "extracted",
        "documents": len(documents),
        "accepted": len(result.accepted),
        "rejected": [r["reason"] for r in result.rejected],
        "output": str(out),
        "next": f"đọc lại {out.name}, điền reviewed_by, rồi: python -m scripts.extract_requirements load --input {out}",
    }


async def documents_for(source: dict) -> list[Document]:
    """Re-read the documents a reviewed file was extracted from, so `load` can re-check its quotes."""
    topics = source.get("topics") or None
    as_of = date.fromisoformat(source["as_of"])
    if source.get("kind") == "db":
        return await documents_from_store(topics=topics, department=source.get("department"),
                                         position=source.get("position"), as_of=as_of)
    path = ROOT / source["input"] if not Path(source["input"]).is_absolute() else Path(source["input"])
    return documents_from_file(
        path, organization=source["organization"], audience=source["audience"], topics=topics, as_of=as_of
    )


async def load(args) -> dict:
    reviewed = json.loads(args.input.read_text(encoding="utf-8"))
    for field in ("name", "source", "items"):
        if field not in reviewed:
            return {"status": "invalid_file", "hint": f"file thiếu khoá bắt buộc '{field}'"}
    if not reviewed.get("reviewed_by") and not args.force:
        return {
            "status": "not_reviewed",
            "hint": "điền reviewed_by trong file (hoặc --force nếu bạn cố ý nạp bản chưa duyệt)",
        }
    if not reviewed["items"]:
        return {"status": "empty", "hint": "file không có yêu cầu nào để nạp"}

    # Cửa kiểm phải chạy LẠI ở đây: file được thiết kế để người sửa tay, nên không thể tin nó chỉ
    # vì lúc rút trích nó đã sạch. Mọi luật của `validate` áp lại trên đúng các tài liệu nguồn.
    try:
        documents = await documents_for(reviewed["source"])
    except (KeyError, ValueError, OSError) as exc:
        return {"status": "source_unreadable", "hint": f"không đọc lại được tài liệu nguồn: {exc}"}
    if not documents:
        return {"status": "source_empty", "hint": "nguồn không còn tài liệu nào khớp; không kiểm lại được câu trích"}
    fields = set(ExtractedRequirement.model_fields)
    checked = validate(
        ExtractedSet(items=[ExtractedRequirement(**{k: v for k, v in item.items() if k in fields})
                            for item in reviewed["items"]]),
        documents,
        descriptions={item["key"]: item["description"] for item in reviewed["items"] if item.get("description")},
    )
    if checked.rejected:
        return {
            "status": "rejected",
            "rejected": [{"title": r["item"]["title"], "reason": r["reason"]} for r in checked.rejected],
            "hint": "sửa hoặc bỏ các mục trên trong file rồi nạp lại; không có mục nào được ghi vào DB",
        }
    reviewed["items"] = checked.accepted
    scope = {
        "position": reviewed.get("position"),
        "department": reviewed.get("department"),
        "contract_type": reviewed.get("contract_type"),
    }
    async with Session() as session:
        async with unit_of_work(session):
            version = await repo.next_version(session, **scope)
            set_id = await repo.create_set(
                session, name=reviewed["name"], version=version, items=reviewed["items"], **scope
            )
            retired = await repo.deactivate_older(session, keep=set_id, **scope)
    return {
        "status": "loaded",
        "set_id": str(set_id),
        "version": version,
        "items": len(reviewed["items"]),
        "retired_older_versions": retired,
    }


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    e = sub.add_parser("extract", help="tài liệu gốc -> file JSON duyệt được (gọi LLM, không ghi DB)")
    e.add_argument(
        "--source",
        choices=("file", "db"),
        default="db",
        help="file = corpus JSONL; db = kho tri thức (documents/doc_chunks) do luồng nhập tài liệu của HR ghi",
    )
    e.add_argument("--input", type=Path, default=None, help="corpus JSONL, bắt buộc khi --source file")
    e.add_argument("--name", required=True, help="tên bộ yêu cầu, VD 'Điều dưỡng · Khoa Nội'")
    e.add_argument(
        "--audience",
        required=True,
        help="vai trò trong tài liệu: nurse | admin | manager. Nhiều vai trò cách nhau bằng dấu phẩy "
        "thì chỉ lấy tài liệu áp dụng cho TẤT CẢ (dùng cho bộ mặc định chung)",
    )
    e.add_argument("--position", default=None, help="vị trí trong Excel; để trống = mọi vị trí")
    e.add_argument("--department", default=None, help="phòng ban; để trống = mọi phòng ban")
    e.add_argument("--contract-type", default=None, dest="contract_type")
    e.add_argument("--organization", default=None)
    e.add_argument("--topics", default=None, help="danh sách trắng topic_key, phân tách bằng dấu phẩy")
    e.add_argument("--as-of", dest="as_of", type=date.fromisoformat, default=date.today())
    e.add_argument("--output", type=Path, default=None)
    e.add_argument("--force", action="store_true", help="ghi đè cả khi bản cũ đã có người duyệt")

    load_cmd = sub.add_parser("load", help="file JSON đã duyệt -> DB (không gọi LLM)")
    load_cmd.add_argument("--input", type=Path, required=True)
    load_cmd.add_argument("--force", action="store_true", help="nạp dù reviewed_by còn trống")
    return p


async def main() -> int:
    args = parser().parse_args()
    try:
        result = await extract(args) if args.command == "extract" else await load(args)
    finally:
        await engine.dispose()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] in {"extracted", "loaded"} else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
