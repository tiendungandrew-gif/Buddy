"""Automatic OCR and issuer matching for the two Hanoi document types."""

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import text

from backend.config import get_settings
from backend.db import Session
from backend.models.auth import AuthenticatedUser
from backend.repositories import credentials as repo
from backend.services.credentials.hanoi import lookup_hanoi_license, lookup_hmu
from backend.services.credentials.images import recognize
from backend.services.credentials.rules import compact, compare, extract_fields, fingerprint, match

logger = logging.getLogger(__name__)


def _diploma_fields(lines: list[dict]) -> dict:
    texts = [line.get("text", "").strip() for line in lines if line.get("text")]
    values = {}
    for index, raw in enumerate(texts):
        folded = compact(raw)
        if "hovaten" in folded:
            value = re.split(r"họ\s*và\s*tên|họ\s*tên", raw, maxsplit=1, flags=re.I)[-1].strip(" :.-")
            values["full_name"] = value or (texts[index + 1] if index + 1 < len(texts) else None)
        if "sohieuvanbang" in folded or folded.startswith("sohieu"):
            value = re.split(r"số\s*hiệu(?:\s*văn\s*bằng)?", raw, maxsplit=1, flags=re.I)[-1].strip(" :.-")
            values["diploma_number"] = value or (texts[index + 1] if index + 1 < len(texts) else None)
    if "daihocyhanoi" in compact(" ".join(texts)):
        values["issuer"] = "Đại học Y Hà Nội"
    return values


def _license_fields(lines: list[dict]) -> tuple[dict, dict]:
    draft = extract_fields(lines)
    fields = {name: value["value"] for name, value in draft.items()}
    if "soyte" in compact(" ".join(line.get("text", "") for line in lines)) and "hanoi" in compact(
            " ".join(line.get("text", "") for line in lines)):
        fields["issuer"] = "Sở Y tế Hà Nội"
    if fields.get("issuer") == "Sở Y tế Hà Nội":
        draft["issuer"]["value"] = fields["issuer"]
    return fields, draft


def automatic_match(document_type: str, fields: dict, source: dict, employee: dict) -> bool:
    if document_type not in {"HMU_UNIVERSITY_DIPLOMA", "KCB_PRACTICE_LICENSE"}:
        return False
    if source.get("outcome") != "FOUND" or source.get("technical_status") != "SUCCEEDED":
        return False
    if source.get("license_status") in {"SUSPENDED", "REVOKED", "EXPIRED"}:
        return False
    record = source.get("fields") or {}
    number = "diploma_number" if document_type == "HMU_UNIVERSITY_DIPLOMA" else "license_number"
    issuer = "daihocyhanoi" if number == "diploma_number" else "soytehanoi"
    if compact(fields.get("issuer") or "") != issuer or compact(record.get("issuer") or "") != issuer:
        return False
    if not fields.get(number) or not record.get(number) or compact(fields[number]) != compact(record[number]):
        return False
    names = (fields.get("full_name"), record.get("full_name"), employee.get("full_name"))
    if not all(names) or len({compact(name) for name in names}) != 1:
        return False
    if number == "license_number":
        if not any(character.isdigit() for character in fields[number]):
            return False
        if (fields.get("expires_on") and
                str(fields["expires_on"]) < datetime.now(timezone(timedelta(hours=7))).date().isoformat()):
            return False
        # The Sở listing includes birth date; require this stable field as well as the name and number.
        dob = (fields.get("date_of_birth"), record.get("date_of_birth"))
        if not all(dob) or match("date_of_birth", *dob) != "EXACT_MATCH":
            return False
        if not employee.get("date_of_birth") or str(employee["date_of_birth"]) != str(dob[0]):
            return False
    comparison = compare(fields, {**record, "license_status": source.get("license_status", "UNKNOWN")}, employee, "FOUND")
    return comparison["overall"] == "NO_CONFLICT_IN_AVAILABLE_FIELDS"


def _pending_reason(output: dict, source: dict) -> str:
    if output.get("technical_status") != "SUCCEEDED":
        return output.get("error_code") or "OCR_FAILED"
    if source.get("outcome") != "FOUND":
        return source.get("error_code") or source.get("outcome") or "SOURCE_UNAVAILABLE"
    return "FIELDS_NOT_EXACT"


async def process_document(
    document_id: UUID, version_id: str, run_id: str, user: AuthenticatedUser,
    *, allow_issuer_lookup: bool = True,
) -> None:
    """Runs after upload commit; rechecks version and profile before every write."""
    try:
        async with Session() as session:
            doc = await repo.document(session, document_id, user)
            if doc["state"].get("version_id") != version_id or doc["state"].get("auto_run_id") != run_id:
                return
            version = await repo.record(session, document_id, version_id, "VERSION")
            pages = []
            for file_id in version["payload"]["file_ids"]:
                file = await repo.one(session, "SELECT body FROM credential_files WHERE id=:id AND retention_until>now()",
                                      id=file_id)
                if not file:
                    raise ValueError("IMAGE_EXPIRED")
                pages.append(bytes(file["body"]))
            profile = await repo.profile(session, doc["employee_id"])
            document_type = doc["document_type"]
        settings = get_settings()
        output = await asyncio.to_thread(recognize, pages, settings.credential_ocr_python,
                                         settings.credential_ocr_timeout_seconds)
        lines = output.get("lines", [])
        if document_type == "HMU_UNIVERSITY_DIPLOMA":
            fields = _diploma_fields(lines)
            output["draft_fields"] = {name: {"value": value, "candidates": [
                {"value": value, "page": line.get("page", 1), "line_id": line.get("line_id"),
                 "ocr_confidence": line.get("confidence")}
                for line in lines if value and compact(value) in compact(line.get("text", ""))][:1]}
                for name, value in fields.items()}
        else:
            fields, output["draft_fields"] = _license_fields(lines)
        output["version_id"] = version_id
        if (allow_issuer_lookup and output.get("technical_status") == "SUCCEEDED" and fields.get("issuer")
                and document_type != "LEGACY_KCB_CERTIFICATE"):
            lookup = lookup_hmu if document_type == "HMU_UNIVERSITY_DIPLOMA" else lookup_hanoi_license
            source = await asyncio.to_thread(lookup, fields)
        else:
            source = {"outcome": "UNAVAILABLE", "technical_status": "FAILED", "fields": {},
                      "license_status": "UNKNOWN", "error_code": (
                          "MANUAL_SOURCE_REVIEW" if not allow_issuer_lookup
                          and output.get("technical_status") == "SUCCEEDED" else "OCR_FIELDS_MISSING")}
        matched = automatic_match(document_type, fields, source, profile)
        async with Session() as session:
            doc = await repo.document(session, document_id, user, lock=True)
            if (doc["state"].get("version_id") != version_id or doc["state"].get("auto_run_id") != run_id
                    or doc["state"].get("auto_status") != "PROCESSING"):
                return
            if fingerprint(await repo.profile(session, doc["employee_id"])) != fingerprint(profile):
                matched = False
                source["error_code"] = "PROFILE_CHANGED"
            ocr_id = await repo.add_record(session, doc, user, "OCR", output)
            state = {"version_id": version_id, "ocr_id": ocr_id,
                     "auto_status": "VERIFIED" if matched and not doc["is_simulation"] else "PENDING",
                     "auto_reason": None if matched and not doc["is_simulation"] else _pending_reason(output, source)}
            if fields.get("full_name") and (fields.get("license_number") or fields.get("diploma_number")):
                extraction_id = await repo.add_record(session, doc, user, "EXTRACTION", {
                    "fields": fields, "method": "AUTO_OCR", "version_id": version_id, "ocr_id": ocr_id,
                    "source_recommendation": {"source_id": (
                        "hmu-diploma-manual" if document_type == "HMU_UNIVERSITY_DIPLOMA" else "hanoi-health-manual")}})
                state["extraction_id"] = extraction_id
                if allow_issuer_lookup:
                    lookup_id = await repo.add_record(session, doc, user, "LOOKUP", {
                        **source, "mode": "AUTOMATED_PUBLIC_LOOKUP", "version_id": version_id,
                        "source": {"name": "Đại học Y Hà Nội" if document_type == "HMU_UNIVERSITY_DIPLOMA"
                                   else "Sở Y tế Hà Nội", "url": source.get("source_url")},
                        "extraction_id": extraction_id, "observed_at": datetime.now(UTC).isoformat()})
                    state["lookup_id"] = lookup_id
                if allow_issuer_lookup and matched and not doc["is_simulation"]:
                    comparison = compare(fields, {**source["fields"], "license_status": "UNKNOWN"}, profile, "FOUND")
                    comparison.update({"profile_hash": fingerprint(profile), "lookup_id": lookup_id,
                        "version_id": version_id, "extraction_id": extraction_id, "lookup_outcome": "FOUND",
                        "license_status": "UNKNOWN", "automated_match": True})
                    comparison_id = await repo.add_record(session, doc, user, "COMPARISON", comparison)
                    state["comparison_id"] = comparison_id
                    state["decision_id"] = await repo.add_record(session, doc, user, "DECISION", {
                        "decision": "ACCEPT_DOCUMENT", "comparison_id": comparison_id,
                        "method": "AUTOMATED_ISSUER_MATCH", "reason": "OCR và nguồn cấp khớp số, tên và dữ liệu bắt buộc"})
            await repo.update_state(session, doc, state)
            if state["auto_status"] == "VERIFIED" and doc["checklist_item_id"]:
                await session.execute(text("""UPDATE plan_items SET status='done',completed_at=now(),
                    completed_by=NULL,evidence=CAST(:evidence AS jsonb) WHERE id=:id"""), {
                    "id": doc["checklist_item_id"],
                    "evidence": repo.json_value({"credential_document_id": str(document_id),
                                                 "decision_id": state["decision_id"], "method": "AUTOMATED_ISSUER_MATCH"})})
            await session.commit()
    except Exception:
        logger.exception("Credential automatic verification failed for %s", document_id)
        async with Session() as session:
            doc = await repo.document(session, document_id, user, lock=True)
            if (doc["state"].get("version_id") == version_id and doc["state"].get("auto_run_id") == run_id
                    and doc["state"].get("auto_status") == "PROCESSING"):
                await repo.update_state(session, doc, {**doc["state"], "auto_status": "PENDING",
                                                       "auto_reason": "AUTO_PROCESSING_FAILED"})
                await session.commit()
