"""Plan evidence with the real embedding model and the real LLM: `python -m eval.plan_evidence.run`.

Needs a database at `alembic upgrade head` seeded with db/seed.sql, HR documents published into
the operational store (`/hr/knowledge`, status `active`), a requirement set loaded from those
documents (`make requirements`), and an LLM key.
Writes eval/results/plan_evidence.json (+ .md). Citation quality is judged by a person afterwards.
"""

import asyncio
import json
import sys
import time
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from tests.test_intake.builders import docx, roster_row, xlsx  # noqa: E402

from backend.api.controllers import intake as controller  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.db import Session, engine  # noqa: E402
from backend.models.auth import AuthenticatedUser  # noqa: E402
from backend.repositories import employees as employees_repo  # noqa: E402
from backend.services.plans import evidence as plan_evidence  # noqa: E402
from backend.services.plans.draft import Requirement  # noqa: E402

OUT = ROOT / "eval/results/plan_evidence.json"
NURSE_SCOPE = {"position": "Điều dưỡng", "department": "Khoa Nội", "contract_type": "probation"}
NURSE_ROSTER = {
    "vi_tri": "Điều dưỡng", "phong_ban": "Khoa Nội", "chi_nhanh": "TP. Hồ Chí Minh",
    "loai_hd": "probation", "ngay_bat_dau": "2026-10-01",
}
HR = AuthenticatedUser(
    user_id=UUID("5eed0000-0000-0000-0000-0000000000a1"), role="hr", employee_id=None, email="sim-hr@bx.example"
)
# Requirements carry the document they were extracted from, and evidence now comes out of that
# same store, so `expected` and `top3` are the same kind of id and compare directly.
CV = [
    "TRẦN THỊ MAI",
    "2019–2024: Điều dưỡng khoa Ngoại, BV Đa khoa tỉnh Y",
    "Chưa dùng hệ thống HIS; quen ghi chép giấy",
    "Chứng chỉ PCCC, Cảnh sát PCCC tỉnh Y, cấp 03/2025",
]


async def coverage_check(settings) -> list[dict]:
    async with Session() as session:
        nurse_set = await employees_repo.best_matching_requirement_set(session, **NURSE_SCOPE)
        if nurse_set is None:
            sys.exit("Chưa có bộ yêu cầu cho Điều dưỡng · Khoa Nội — chạy `make requirements`")
        requirements = [
            Requirement.from_row(r) for r in await employees_repo.list_requirements(session, nurse_set["id"])
        ]
        rows = []
        for r in requirements:
            evidence = await plan_evidence.gather(session, NURSE_ROSTER, [r])
            got = [e.citation["document_id"] for e in evidence]
            rows.append(
                {
                    "requirement": r.key,
                    "title": r.title,
                    "retrieved": got,
                    "expected": r.source_document_id,
                    # Yêu cầu không ghi xuất xứ thì chỉ hỏi được "có tài liệu nào đỡ không".
                    "supported": (
                        str(r.source_document_id) in got if r.source_document_id else bool(got)
                    ),
                }
            )
        return rows


async def run_batch(label: str) -> dict:
    rows = [
        roster_row(
            **{
                "Họ tên": "Trần Thị Mai",
                "Email cá nhân": f"mai.{label}@example.com",
                "SĐT": "0911000001",
                "File CV": "mai.docx",
            }
        ),
        roster_row(
            **{
                "Họ tên": "Lê Văn Tập",
                "Email cá nhân": f"tap.{label}@example.com",
                "SĐT": "0911000002",
                "File CV": None,
                "Loại HĐ": "Thực tập",
            }
        ),
        roster_row(
            **{
                "Họ tên": "Đỗ Bác Sĩ",
                "Email cá nhân": f"bs.{label}@example.com",
                "SĐT": "0911000003",
                "File CV": None,
                "Vị trí": "Bác sĩ",
            }
        ),
    ]
    async with Session() as session:
        batch = await controller.create_batch(
            session,
            HR,
            roster=controller.UploadedFile("ds.xlsx", xlsx(rows)),
            cvs=[controller.UploadedFile("mai.docx", docx(*CV))],
        )
    started = time.monotonic()
    await controller.process_batch(batch)
    elapsed = time.monotonic() - started
    async with Session() as session:
        out = await controller.get_batch(session, batch)
    people = []
    for item in out.items:
        cited = [d for d in item.draft_items or [] if (d.get("rationale") or {}).get("citation")]
        people.append(
            {
                "name": item.roster["ho_ten"],
                "position": item.roster["vi_tri"],
                "contract": item.roster["loai_hd"],
                "items": len(item.draft_items or []),
                "cited_items": len(cited),
                "flags": item.flags,
                "evidence_not_found": sum(r["reason"] == "evidence_not_found" for r in item.rejected_items),
                "citations": [
                    {
                        "item": d["title"],
                        "description": d["description"],
                        "document": d["rationale"]["citation"]["document_id"],
                        "synthetic": d["rationale"]["citation"]["synthetic"],
                    }
                    for d in cited
                ],
            }
        )
    return {"label": label, "seconds": round(elapsed, 1), "people": people}


async def main() -> None:
    settings = get_settings()
    if not settings.plan_evidence_enabled:
        sys.exit("PLAN_EVIDENCE_ENABLED=false — bật lên để chạy eval này")
    report = {
        "embedding_model": settings.operational_embedding_name,
        "llm_model": settings.model_small,
        "coverage": await coverage_check(settings),
    }
    if not any(c["retrieved"] for c in report["coverage"]):
        sys.exit("Kho tri thức chưa có tài liệu active nào khớp phạm vi Điều dưỡng · Khoa Nội")
    settings.plan_evidence_enabled = False
    report["off"] = await run_batch("off")
    settings.plan_evidence_enabled = True
    report["on"] = await run_batch("on")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    await engine.dispose()
    print(
        json.dumps(
            {
                "coverage": [(c["requirement"], c["supported"]) for c in report["coverage"]],
                "seconds": {"off": report["off"]["seconds"], "on": report["on"]["seconds"]},
                "on": [
                    (p["name"], p["items"], p["cited_items"], p["evidence_not_found"])
                    for p in report["on"]["people"]
                ],
            },
            ensure_ascii=False,
            indent=1,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
