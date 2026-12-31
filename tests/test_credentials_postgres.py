"""Opt-in real PostgreSQL API tests. Each test rolls back its isolated transaction."""

import asyncio
import io
import os
import sys
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from backend.auth import create_access_token
from backend.db import get_session
from backend.main import app
from backend.services.credentials.sources import MockLookupAdapter

pytestmark = pytest.mark.asyncio


@pytest.fixture(scope="session")
def event_loop_policy():
    return asyncio.WindowsSelectorEventLoopPolicy() if sys.platform == "win32" else asyncio.DefaultEventLoopPolicy()


@pytest_asyncio.fixture
async def workflow(monkeypatch):
    url = os.getenv("CREDENTIAL_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set CREDENTIAL_TEST_DATABASE_URL to a disposable migrated PostgreSQL database")
    if "test" not in url.rsplit("/", 1)[-1]:
        pytest.fail("Credential tests require an explicitly named test database")
    # These tests verify the manual workflow on a rollback-only transaction. The
    # OCR/issuer worker opens a separate connection and cannot see uncommitted
    # fixtures; keep that external worker isolated from manual API assertions.
    monkeypatch.setattr("backend.api.routes.credentials.process_document", AsyncMock())
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://"))
    async with engine.connect() as conn:
        outer = await conn.begin()
        actors = {}
        for name, role in (("owner", "employee"), ("other", "employee"), ("hr", "hr"),
                           ("approver", "approver")):
            staff_id, user_id, employee_id = uuid4(), uuid4(), uuid4() if role == "employee" else None
            await conn.execute(text("INSERT INTO staff(id,full_name) VALUES (:id,'Nguyễn Minh An')"), {"id": staff_id})
            await conn.execute(text("INSERT INTO users(id,staff_id,email,password_hash,role) VALUES (:id,:staff,:email,'unused',:role)"),
                               {"id": user_id, "staff": staff_id, "email": f"{user_id}@example.invalid", "role": role})
            if employee_id:
                await conn.execute(text("""INSERT INTO employees(id,staff_id,position,department,branch,contract_type,start_date)
                    VALUES (:id,:staff,'Bác sĩ','Khoa giả lập','TEST','fulltime',current_date)"""), {"id": employee_id, "staff": staff_id})
                await conn.execute(text("INSERT INTO onboarding_plans(employee_id,status) VALUES (:id,'active')"), {"id": employee_id})
                await conn.execute(text("""INSERT INTO credential_profiles(employee_id,date_of_birth,provenance)
                    VALUES (:id,'1993-04-21','SELF_DECLARED')"""), {"id": employee_id})
            token, _ = create_access_token(user_id=user_id, email=f"{user_id}@example.invalid", role=role, employee_id=employee_id)
            actors[name] = {"Authorization": f"Bearer {token}"}
            actors[f"{name}_id"] = employee_id
            actors[f"{name}_user"] = user_id

        async def session_override():
            async with AsyncSession(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                yield session

        app.dependency_overrides[get_session] = session_override
        stream = io.BytesIO()
        Image.new("RGB", (900, 900), "white").save(stream, "PNG")
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield Flow(client, actors, conn, stream.getvalue())
        app.dependency_overrides.pop(get_session, None)
        await outer.rollback()
    await engine.dispose()


class Flow:
    def __init__(self, client, actors, conn, image):
        self.client, self.actors, self.conn, self.image = client, actors, conn, image
        self.doc, self.rev = None, 0
        self.fields = MockLookupAdapter().lookup({"license_number": "MOCK-0042"})["fields"]

    async def request(self, suffix, *, actor="hr", expected=200, key=None, **payload):
        response = await self.client.post(f"/api/v1/credentials/documents/{self.doc}/{suffix}",
            headers={**self.actors[actor], "Idempotency-Key": str(key or uuid4())},
            json={"expected_revision": self.rev, **payload})
        assert response.status_code == expected, response.text
        if expected == 200:
            self.rev = response.json()["revision"]
        return response

    async def create(self, simulation=False):
        response = await self.client.post("/api/v1/credentials/documents", headers={**self.actors["owner"], "Idempotency-Key": str(uuid4())},
                                          json={"is_simulation": simulation})
        assert response.status_code == 201, response.text
        self.doc = response.json()["id"]
        await self.upload()
        await self.request("extractions", actor="owner", fields=self.fields, pages_complete=True, reason="Synthetic test")

    async def upload(self, suffix="versions", actor="owner"):
        response = await self.client.post(f"/api/v1/credentials/documents/{self.doc}/{suffix}",
            headers={**self.actors[actor], "Idempotency-Key": str(uuid4())}, data={"expected_revision": str(self.rev)},
            files=[("files", ("synthetic.png", self.image, "image/png"))])
        assert response.status_code == 200, response.text
        self.rev = response.json()["revision"]
        return response.json()

    async def detail(self, actor="hr"):
        return await self.client.get(f"/api/v1/credentials/documents/{self.doc}", headers=self.actors[actor])

    async def manual(self, outcome="FOUND", status="UNKNOWN"):
        await self.request("lookups", source_id="issuer-confirmation")
        evidence = (await self.upload("evidence", "hr"))["evidence_ids"]
        lookup_id = (await self.detail()).json()["state"]["lookup_id"]
        await self.request("manual-result", lookup_id=lookup_id, outcome=outcome,
            fields=self.fields if outcome == "FOUND" else {}, license_status=status,
            status_quote="Test source explicitly says this" if status != "UNKNOWN" else None,
            reference="TEST confirmation", observed_at=datetime.now(UTC).isoformat(), evidence_ids=evidence,
            note="Synthetic evidence only in isolated test DB", permitted_use_confirmed=True)

    async def decide(self, decision="ACCEPT_DOCUMENT", expected=200):
        comparison = (await self.detail("approver")).json()["state"]["comparison_id"]
        return await self.request("decisions", actor="approver", expected=expected,
            comparison_id=comparison, decision=decision,
            reason="Synthetic review", identity_check="Test identity review", scope_review="Test scope review", validity_review="Test validity review")


async def test_manual_review_completes_then_profile_change_reopens(workflow):
    f = workflow
    await f.create()
    await f.manual()
    await f.decide()
    detail = (await f.detail()).json()
    item_id = detail["checklist_item_id"]
    assert (await f.conn.execute(text("SELECT status FROM plan_items WHERE id=:id"), {"id": item_id})).scalar() == "done"
    response = await f.client.put(f'/api/v1/credentials/profile/{f.actors["owner_id"]}', headers={**f.actors["hr"], "Idempotency-Key": str(uuid4())},
        json={"expected_version": 0, "date_of_birth": "1993-04-21", "provenance": "HR_CHECKED", "reason": "Test verified"})
    assert response.status_code == 200, response.text
    changed = (await f.detail()).json()
    assert "comparison_id" not in changed["state"] and "decision_id" not in changed["state"]
    assert (await f.conn.execute(text("SELECT status FROM plan_items WHERE id=:id"), {"id": item_id})).scalar() == "waiting_approval"
    assert any(r["kind"] == "DECISION" and not r["is_current"] for r in changed["records"])


async def test_private_files_and_role_enforcement(workflow):
    f = workflow
    await f.create()
    assert (await f.detail("other")).status_code == 404
    detail = (await f.detail()).json()
    file_id = detail["files"][0]["id"]
    path = f"/api/v1/credentials/documents/{f.doc}/files/{file_id}"
    assert (await f.client.get(path, headers=f.actors["other"])).status_code == 404
    assert (await f.client.get(path)).status_code == 401
    response = await f.client.get(path, headers=f.actors["owner"])
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    await f.request("lookups", actor="owner", source_id="issuer-confirmation", expected=403)
    await f.request("decisions", actor="hr", comparison_id=str(uuid4()), decision="ESCALATE",
                    reason="HR must not decide", expected=403)
    await f.request("lookups", source_id="medinet-current", expected=403)
    await f.request("lookups", source_id="mock-v1", expected=403)
    await f.conn.execute(text("UPDATE users SET is_active=false WHERE id=:id"), {"id": f.actors["owner_user"]})
    assert (await f.detail("owner")).status_code == 401


async def test_uploaded_plan_evidence_is_private_and_hr_can_confirm(workflow):
    f = workflow
    plan = (await f.conn.execute(text("SELECT id FROM onboarding_plans WHERE employee_id=:id"),
                                 {"id": f.actors["owner_id"]})).scalar_one()
    item_id = uuid4()
    await f.conn.execute(text("""INSERT INTO plan_items(id,plan_id,title,phase,verify_by,action_type)
        VALUES (:id,:plan,'Nộp minh chứng','week1','approver','evidence')"""), {"id": item_id, "plan": plan})
    response = await f.client.post(f"/api/v1/me/checklist/{item_id}/evidence-files",
                                   headers=f.actors["owner"], data={"note": "Đã học"},
                                   files={"files": ("proof.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")})
    assert response.status_code == 200, response.text
    evidence = response.json()["evidence"]
    file_id = evidence["files"][0]["id"]
    assert response.json()["status"] == "waiting_approval"
    path = f"/api/v1/evidence-files/{file_id}"
    assert (await f.client.get(path, headers=f.actors["owner"])).content == b"%PDF-1.4\n%%EOF"
    assert (await f.client.get(path, headers=f.actors["other"])).status_code == 404
    assert (await f.client.get(path, headers=f.actors["hr"])).status_code == 200
    decision = await f.client.patch(f"/api/v1/hr/plans/{plan}/items/{item_id}",
                                    headers=f.actors["hr"],
                                    json={"status": "done", "reason": "Đã kiểm tra file minh chứng"})
    assert decision.status_code == 200, decision.text
    assert (await f.conn.execute(text("SELECT status FROM plan_items WHERE id=:id"), {"id": item_id})).scalar_one() == "done"


async def test_hr_notice_reaches_only_its_department(workflow):
    f = workflow
    await f.conn.execute(text("UPDATE employees SET department='Khoa khác' WHERE id=:id"),
                         {"id": f.actors["other_id"]})
    now = datetime.now(UTC)
    response = await f.client.post("/api/v1/hr/notices", headers=f.actors["hr"], json={
        "title": "Đổi phòng đào tạo", "body": "Đến tầng 2", "priority": "urgent",
        "authority": "Trưởng phòng HR", "effective_from": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(days=1)).isoformat(),
        "scope": {"department": ["Khoa giả lập"]},
    })
    assert response.status_code == 201, response.text
    mine = await f.client.get("/api/v1/me/notices", headers=f.actors["owner"])
    other = await f.client.get("/api/v1/me/notices", headers=f.actors["other"])
    assert any(row["id"] == response.json()["id"] for row in mine.json())
    assert all(row["id"] != response.json()["id"] for row in other.json())


async def test_changeset_detail_uses_current_database_rows(workflow):
    f = workflow
    created = await f.client.post("/api/v1/hr/knowledge/changesets", headers=f.actors["hr"],
                                  json={"title": "Cập nhật lịch đào tạo"})
    assert created.status_code == 201, created.text
    detail = await f.client.get(f"/api/v1/hr/knowledge/changesets/{created.json()['id']}", headers=f.actors["hr"])
    assert detail.status_code == 200
    assert detail.json()["title"] == "Cập nhật lịch đào tạo"
    assert detail.json()["documents"] == []


async def test_mock_cannot_complete_real_checklist(workflow):
    f = workflow
    await f.create(simulation=True)
    await f.request("lookups", source_id="mock-v1")
    detail = (await f.detail()).json()
    assert detail["state"]["comparison_id"]
    assert detail["state"]["verification_route"] == "READY_FOR_PROFESSIONAL_REVIEW"
    await f.decide(expected=403)
    assert (await f.detail()).json()["checklist_item_id"] is None


@pytest.mark.parametrize("outcome,status", [("NOT_FOUND", "UNKNOWN"), ("UNAVAILABLE", "UNKNOWN"), ("FOUND", "REVOKED")])
async def test_unresolved_results_cannot_be_accepted(workflow, outcome, status):
    f = workflow
    await f.create()
    await f.manual(outcome, status)
    detail = (await f.detail()).json()
    assert detail["state"]["verification_route"] == "ESCALATE_TO_APPROVER"
    await f.decide(expected=409)
    await f.decide(decision="ESCALATE")


async def test_idempotency_staleness_and_new_image(workflow):
    f = workflow
    await f.create()
    key, revision = uuid4(), f.rev
    first = await f.request("lookups", source_id="issuer-confirmation", key=key)
    f.rev = revision
    replay = await f.request("lookups", source_id="issuer-confirmation", key=key)
    assert first.json() == replay.json()
    await f.request("lookups", source_id="issuer-confirmation", key=key, expected=409)
    await f.manual()
    old = (await f.detail()).json()["state"]["comparison_id"]
    await f.upload()
    state = (await f.detail()).json()["state"]
    assert set(state) == {"version_id", "auto_run_id", "auto_status"}
    assert state["auto_status"] == "PROCESSING"
    assert old not in state.values()  # The previous comparison cannot authorize the new image.
    await f.request("decisions", actor="approver", comparison_id=old, decision="ACCEPT_DOCUMENT", reason="Stale review", expected=409)


async def test_record_history_is_immutable_and_generic_checklist_cannot_bypass(workflow):
    f = workflow
    await f.create()
    detail = (await f.detail()).json()
    for sql, params in [
        ("UPDATE credential_records SET payload='{}' WHERE id=:id", {"id": detail["state"]["extraction_id"]}),
        ("UPDATE plan_items SET status='done',completed_at=now() WHERE id=:id", {"id": detail["checklist_item_id"]}),
    ]:
        nested = await f.conn.begin_nested()
        with pytest.raises(Exception, match="credential"):
            await f.conn.execute(text(sql), params)
        await nested.rollback()


async def test_name_conflict_and_expired_evidence_block_acceptance(workflow):
    f = workflow
    await f.create()
    f.fields = {**f.fields, "full_name": "Trần Hải Bình"}
    await f.manual()
    await f.decide(expected=409)
    f.fields = {**f.fields, "full_name": "Nguyễn Minh An"}
    await f.manual()
    await f.conn.execute(text("UPDATE credential_files SET retention_until=now()-interval '1 second' WHERE document_id=:id"), {"id": f.doc})
    await f.decide(expected=409)


async def test_explicit_expiry_is_not_overridden_by_a_free_text_review(workflow):
    f = workflow
    f.fields = {**f.fields, "expires_on": "2025-12-31"}
    await f.create()
    await f.manual()
    await f.decide(expected=409)


async def test_real_cpu_ocr_then_human_confirmation_and_manual_review(workflow, monkeypatch):
    from pathlib import Path

    from backend.config import get_settings

    python = os.getenv("CREDENTIAL_TEST_OCR_PYTHON")
    if not python:
        pytest.skip("Opt-in CPU OCR test requires local OCR environment and generated fixture")
    monkeypatch.setattr(get_settings(), "credential_ocr_python", python)
    f = workflow
    f.image = Path(".venv/credential-demo/mock-license.png").read_bytes()
    await f.create()
    await f.request("ocr", actor="owner")
    detail = (await f.detail()).json()
    ocr = next(r["payload"] for r in detail["records"] if r["kind"] == "OCR")
    assert ocr["technical_status"] == "SUCCEEDED"
    assert ocr["draft_fields"]["license_number"]["value"] == "MOCK-0042"
    assert "extraction_id" not in detail["state"]
    await f.request("extractions", actor="owner", fields=f.fields, pages_complete=True, reason="Human corrects synthetic OCR")
    await f.manual()
    await f.decide()


async def test_retention_purges_derived_personal_data_and_reopens_checklist(workflow):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("credential_retention", Path("scripts/purge_credentials.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    f = workflow
    await f.create()
    await f.manual()
    await f.decide()
    await f.conn.execute(text("UPDATE credential_files SET retention_until=now()-interval '1 second' WHERE document_id=:id"), {"id": f.doc})

    class ConnectionAdapter:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, sql, params=()):
            return self.connection.exec_driver_sql(sql, params)

    count = await f.conn.run_sync(lambda connection: module.purge(ConnectionAdapter(connection), apply=True))
    assert count == 1
    detail = (await f.detail()).json()
    assert detail["state"] == {} and detail["records"] == [] and detail["files"] == []
    assert (await f.conn.execute(text("SELECT status FROM plan_items WHERE id=:id"), {"id": detail["checklist_item_id"]})).scalar() == "waiting_approval"


async def test_session_and_cookie_logout(workflow):
    f = workflow
    response = await f.client.get("/api/v1/credentials/session", headers=f.actors["owner"])
    assert response.status_code == 200 and response.json()["role"] == "employee"
    assert response.json()["employee_id"] == str(f.actors["owner_id"])
    f.client.cookies.set("access_token", f.actors["owner"]["Authorization"].removeprefix("Bearer "))
    assert (await f.client.get("/api/v1/credentials/session")).status_code == 200
    response = await f.client.post("/api/v1/credentials/logout")
    assert response.status_code == 200 and 'Max-Age=0' in response.headers["set-cookie"]


async def test_llm_draft_versions_invalidate_review_and_preserve_original_ocr(workflow, monkeypatch):
    from backend.api.routes import credentials
    from backend.services.credentials.rules import extract_fields

    f = workflow
    await f.create()
    synthetic_lines = [{"text": "Họ tên: Nguyễn Minh An", "page": 1, "confidence": 0.9}]
    monkeypatch.setattr(credentials, "recognize", lambda *args: {"technical_status": "SUCCEEDED", "lines": synthetic_lines})
    await f.request("ocr", actor="owner")
    original = (await f.detail()).json()["state"]["ocr_id"]
    await f.request("extractions", actor="owner", fields=f.fields, pages_complete=True, reason="Synthetic confirmation")
    await f.manual()
    await f.decide()

    async def fake_extract(lines, pages, settings):
        assert lines == synthetic_lines
        assert set(pages[0]) == {"page", "width", "height"}
        return {"technical_status": "SUCCEEDED", "draft_fields": extract_fields(lines),
                "model": "MOCK-TEST-ONLY", "requires_confirmation": True}

    monkeypatch.setattr(credentials, "extract_with_llm", fake_extract)
    await f.request("llm-extraction", actor="owner")
    detail = (await f.detail()).json()
    assert set(detail["state"]) == {"version_id", "ocr_id"}
    assert detail["state"]["ocr_id"] != original
    new_ocr = next(r["payload"] for r in detail["records"] if str(r["id"]) == detail["state"]["ocr_id"])
    assert new_ocr["previous_ocr_id"] == original and new_ocr["lines"] == synthetic_lines
    assert "rule_draft_fields" in new_ocr
    assert (await f.conn.execute(text("SELECT status FROM plan_items WHERE id=:id"), {"id": detail["checklist_item_id"]})).scalar() == "waiting_approval"


async def test_llm_failure_is_separate_from_successful_ocr(workflow, monkeypatch):
    from backend.api.routes import credentials

    f = workflow
    await f.create()
    monkeypatch.setattr(credentials, "recognize", lambda *args: {"technical_status": "SUCCEEDED", "lines": []})
    await f.request("ocr", actor="owner")

    async def timeout(*args):
        return {"technical_status": "FAILED", "error_code": "LLM_TIMEOUT"}

    monkeypatch.setattr(credentials, "extract_with_llm", timeout)
    await f.request("llm-extraction", actor="owner")
    detail = (await f.detail()).json()
    payload = next(r["payload"] for r in detail["records"] if str(r["id"]) == detail["state"]["ocr_id"])
    assert payload["technical_status"] == "SUCCEEDED"
    assert payload["llm"]["technical_status"] == "FAILED"
    assert payload["draft_fields"] == payload["rule_draft_fields"]
