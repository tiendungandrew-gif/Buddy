"""Bring credential images submitted through a checklist into the OCR workflow."""

import asyncio
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.exceptions import InvalidInputError, NotFoundError
from backend.models.auth import AuthenticatedUser
from backend.repositories import credentials as repo
from backend.services.credentials.images import inspect_image


def document_type_for(title: str) -> str | None:
    name = title.casefold()
    if "bằng" in name and ("đại học" in name or "tốt nghiệp" in name):
        return "HMU_UNIVERSITY_DIPLOMA"
    if "chứng chỉ hành nghề" in name or "cchn" in name:
        return "LEGACY_KCB_CERTIFICATE"
    if "giấy phép hành nghề" in name:
        return "KCB_PRACTICE_LICENSE"
    return None


async def prepare_ocr(
    session: AsyncSession, user: AuthenticatedUser, item_id: UUID,
) -> tuple[UUID, str | None, str | None] | None:
    item = (await session.execute(text("""SELECT pi.title, e.id AS employee_id
        FROM plan_items pi JOIN onboarding_plans op ON op.id=pi.plan_id
        JOIN employees e ON e.id=op.employee_id
        WHERE pi.id=:item AND op.status='active' AND pi.status='waiting_approval'
          AND (:hr OR e.id=:employee)
        FOR UPDATE OF pi"""), {"item": item_id, "hr": user.role == "hr", "employee": user.employee_id})).mappings().one_or_none()
    if item is None:
        raise NotFoundError("Không tìm thấy mục giấy tờ đang chờ xác nhận")
    document_type = document_type_for(item["title"])
    if document_type is None:
        return None
    files = (await session.execute(text("""SELECT id, body FROM plan_evidence_files
        WHERE item_id=:item ORDER BY created_at,id"""), {"item": item_id})).mappings().all()
    if not files:
        return None
    if len(files) > 4:
        raise InvalidInputError("OCR nhận tối đa 4 ảnh cho một giấy tờ")

    source_ids = [str(file["id"]) for file in files]
    existing = await repo.one(session, "SELECT * FROM credential_documents WHERE checklist_item_id=:item FOR UPDATE", item=item_id)
    if existing and existing["state"].get("version_id"):
        previous = await repo.record(session, existing["id"], existing["state"]["version_id"], "VERSION")
        if previous["payload"].get("source_evidence_ids") == source_ids:
            if existing["state"].get("auto_status") in ("PROCESSING", "VERIFIED"):
                return existing["id"], None, None
            run_id = str(uuid4())
            await repo.update_state(session, existing, {
                "version_id": existing["state"]["version_id"],
                "auto_status": "PROCESSING", "auto_run_id": run_id,
            }, reopen=True)
            await session.commit()
            return existing["id"], existing["state"]["version_id"], run_id

    images = []
    for file in files:
        data = bytes(file["body"])
        metadata = await asyncio.to_thread(inspect_image, data)
        metadata.pop("normalized_png")
        images.append((data, metadata))

    document_id = existing["id"] if existing else uuid4()
    if not existing:
        await session.execute(text("""INSERT INTO credential_documents
            (id,employee_id,organization,document_type,is_simulation,checklist_item_id,created_by)
            VALUES (:id,:employee,:org,:type,false,:item,:actor)"""), {
                "id": document_id, "employee": item["employee_id"],
                "org": get_settings().operational_organization, "type": document_type,
                "item": item_id, "actor": user.user_id,
            })
    document = await repo.document(session, document_id, user, lock=True)
    image_ids = [await repo.save_file(session, document, user, data, metadata, "IMAGE") for data, metadata in images]
    version_id = await repo.add_record(session, document, user, "VERSION", {
        "file_ids": image_ids, "source_evidence_ids": source_ids,
        "previous_version_id": document["state"].get("version_id"),
    })
    run_id = str(uuid4())
    await repo.update_state(session, document, {
        "version_id": version_id, "auto_status": "PROCESSING", "auto_run_id": run_id,
    }, reopen=True)
    await session.commit()
    return document_id, version_id, run_id
