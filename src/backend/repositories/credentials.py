"""SQL primitives for the single-organization credential module; caller owns transactions."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import text

from backend.config import get_settings
from backend.exceptions import ConflictError, NotFoundError
from backend.services.credentials.rules import fingerprint


def json_value(value):
    return json.dumps(value, ensure_ascii=False, default=str)


async def one(session, sql, **params):
    row = (await session.execute(text(sql), params)).mappings().one_or_none()
    return dict(row) if row else None


async def all_rows(session, sql, **params):
    return [dict(row) for row in (await session.execute(text(sql), params)).mappings().all()]


async def document(session, document_id, user, *, lock=False):
    row = await one(session, """
        SELECT * FROM credential_documents WHERE id=:id AND organization=:org
        AND (:reviewer OR employee_id=:employee_id)
    """ + (" FOR UPDATE" if lock else ""), id=document_id,
                    org=get_settings().operational_organization,
                    reviewer=user.role in ("hr", "approver"), employee_id=user.employee_id)
    if not row:
        raise NotFoundError("Không tìm thấy hồ sơ giấy tờ")
    return row


async def profile(session, employee_id):
    row = await one(session, """
        SELECT e.id,e.position,e.department,s.full_name,p.date_of_birth,
            p.identity_document_type,p.identity_document_number,
            p.identity_document_issued_on,p.identity_document_issuer,
            COALESCE(p.version,0) AS profile_version,COALESCE(p.provenance,'SELF_DECLARED') AS provenance
        FROM employees e JOIN staff s ON s.id=e.staff_id
        LEFT JOIN credential_profiles p ON p.employee_id=e.id WHERE e.id=:id
    """, id=employee_id)
    if not row:
        raise NotFoundError("Nhân viên không tồn tại")
    return json.loads(json_value(row))


async def record(session, doc_id, record_id, kind):
    row = await one(session, """SELECT * FROM credential_records
        WHERE id=:id AND document_id=:doc AND kind=:kind""", id=record_id, doc=doc_id, kind=kind)
    if not row:
        raise ConflictError(f"Thiếu bản {kind} đúng phiên bản")
    return row


async def add_record(session, doc, user, kind, payload):
    record_id = str(uuid4())
    await session.execute(text("""INSERT INTO credential_records(id,document_id,kind,payload,created_by)
        VALUES (:id,:doc,:kind,CAST(:payload AS jsonb),:actor)"""),
        {"id": record_id, "doc": doc["id"], "kind": kind, "payload": json_value(payload), "actor": user.user_id})
    await audit(session, user, f"credential.{kind.lower()}", doc["id"], {"record_id": record_id})
    return record_id


async def audit(session, user, action, target, payload):
    await session.execute(text("""INSERT INTO audit_log(actor_user_id,action,target_type,target_id,payload)
        VALUES (:actor,:action,'credential',:target,CAST(:payload AS jsonb))"""),
        {"actor": user.user_id, "action": action, "target": str(target), "payload": json_value(payload)})


async def update_state(session, doc, state, *, reopen=False):
    row = await one(session, """UPDATE credential_documents SET state=CAST(:state AS jsonb),
        revision=revision+1,updated_at=now() WHERE id=:id RETURNING id,revision""",
                    id=doc["id"], state=json_value(state))
    if reopen and doc["checklist_item_id"]:
        await session.execute(text("""UPDATE plan_items SET status='waiting_approval',completed_at=NULL,completed_by=NULL
            WHERE id=:id"""), {"id": doc["checklist_item_id"]})
    return json.loads(json_value(row))


async def save_file(session, doc, user, data, metadata, kind):
    file_id = str(uuid4())
    await session.execute(text("""INSERT INTO credential_files
        (id,document_id,kind,content_type,body,sha256,metadata,created_by,retention_until)
        VALUES (:id,:doc,:kind,:mime,:body,:hash,CAST(:meta AS jsonb),:actor,:until)"""),
        {"id": file_id, "doc": doc["id"], "kind": kind, "mime": metadata["mime"], "body": data,
         "hash": hashlib.sha256(data).hexdigest(), "meta": json_value(metadata), "actor": user.user_id,
         "until": datetime.now(UTC) + timedelta(days=get_settings().credential_retention_days)})
    await audit(session, user, "credential.file_uploaded", doc["id"], {"file_id": file_id, "kind": kind})
    return file_id


async def replay(session, user, key, operation, payload):
    digest = fingerprint({"operation": operation, "payload": payload})
    # Transaction-scoped advisory lock also serializes the first request before a row exists.
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                          {"key": f"credential:{user.user_id}:{key}"})
    row = await one(session, "SELECT * FROM credential_requests WHERE actor_id=:actor AND request_key=:key",
                    actor=user.user_id, key=key)
    if row and row["request_hash"] != digest:
        raise ConflictError("Idempotency-Key đã dùng với nội dung khác")
    return digest, row["result"] if row else None


async def finish(session, user, key, digest, result):
    await session.execute(text("""INSERT INTO credential_requests(actor_id,request_key,request_hash,result)
        VALUES (:actor,:key,:hash,CAST(:result AS jsonb))"""),
        {"actor": user.user_id, "key": key, "hash": digest, "result": json_value(result)})
    await session.commit()
    return result
