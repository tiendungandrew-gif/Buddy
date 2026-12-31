"""Opt-in API journey on a disposable migrated PostgreSQL database."""

from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.test_credentials_postgres import workflow  # noqa: F401 - rollback fixture

pytestmark = pytest.mark.asyncio


async def test_hr_can_create_department_reviewer_account(workflow):  # noqa: F811
    f = workflow
    email = f"reviewer-{uuid4().hex[:8]}@example.invalid"
    created = await f.client.post("/api/v1/hr/department-reviewers", headers=f.actors["hr"], json={
        "full_name": "Người phụ trách YHCT", "email": email, "department": "Khoa giả lập",
    })
    assert created.status_code == 201, created.text
    assert created.headers["Cache-Control"] == "no-store"
    password = created.json()["initial_password"]
    assert len(password) >= 20
    login = await f.client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    assert login.json()["role"] == "approver"
    duplicate = await f.client.post("/api/v1/hr/department-reviewers", headers=f.actors["hr"], json={
        "full_name": "Người phụ trách YHCT", "email": email, "department": "Khoa giả lập",
    })
    assert duplicate.status_code == 409


async def test_reviewer_can_be_created_before_the_department_has_any_employee(workflow):  # noqa: F811
    """Server mới chưa nhập nhân viên: khoa đã có bộ yêu cầu đang dùng vẫn cấp được người phụ trách."""
    f = workflow
    department = f"Khoa chưa có người {uuid4().hex[:6]}"

    async def create(name):
        return await f.client.post("/api/v1/hr/department-reviewers", headers=f.actors["hr"], json={
            "full_name": "Người phụ trách mới", "email": f"r-{uuid4().hex[:8]}@example.invalid", "department": name,
        })

    refused = await create(department)
    assert refused.status_code == 422 and "bộ yêu cầu" in refused.json()["error"]["message"]
    await f.conn.execute(text("INSERT INTO requirement_sets(id,name,department,is_active) VALUES (:id,'Bộ test',:d,false)"),
                         {"id": uuid4(), "d": department})
    assert (await create(department)).status_code == 422  # bản nháp chưa duyệt không tính
    await f.conn.execute(text("UPDATE requirement_sets SET is_active=true WHERE department=:d"), {"d": department})
    assert (await create(department)).status_code == 201


async def test_department_review_text_audio_and_scope(workflow):  # noqa: F811
    f = workflow
    employee_id = f.actors["owner_id"]
    reviewer_id = f.actors["approver_user"]
    plan_id = (await f.conn.execute(text("SELECT id FROM onboarding_plans WHERE employee_id=:id"),
                                    {"id": employee_id})).scalar_one()
    item_id = uuid4()
    # Dấu hiệu "thực hành" chỉ nằm ở mô tả: cổng gửi/duyệt phải đọc cùng các cột FE dùng để hiện bước này.
    await f.conn.execute(text("""
        INSERT INTO plan_items(id,plan_id,title,description,phase,action_type,verify_by,status,origin,required)
        VALUES (:id,:plan,'Đạt bài kiểm soát nhiễm khuẩn','Đạt từ 80% cùng phiếu quan sát thực hành',
                'day30','check','self','pending','hr',true)
    """), {"id": item_id, "plan": plan_id})
    await f.conn.execute(text("UPDATE staff SET department='Khoa khác' WHERE id=(SELECT staff_id FROM users WHERE id=:id)"),
                         {"id": reviewer_id})
    path = f"/api/v1/me/checklist/{item_id}"
    # Người mới không có đường tự đánh dấu xong (PATCH đã gỡ) — chỉ gửi khoa đánh giá.
    assert (await f.client.patch(path, headers=f.actors["owner"], json={"status": "done"})).status_code == 404
    sent = await f.client.post(f"{path}/department-review", headers=f.actors["owner"], json={"note": "Đã trao đổi"})
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "waiting_approval"
    assert (await f.client.get("/api/v1/approver/department-reviews", headers=f.actors["approver"])).json() == []
    reply = f"/api/v1/approver/department-reviews/{item_id}/decision"
    denied = await f.client.post(reply, headers=f.actors["approver"], data={"decision": "approved", "feedback_text": "Đạt"})
    assert denied.status_code == 403
    await f.conn.execute(text("UPDATE staff SET department='Khoa giả lập' WHERE id=(SELECT staff_id FROM users WHERE id=:id)"),
                         {"id": reviewer_id})
    queue = (await f.client.get("/api/v1/approver/department-reviews", headers=f.actors["approver"])).json()
    assert [entry["id"] for entry in queue] == [str(item_id)]
    returned = await f.client.post(reply, headers=f.actors["approver"], data={"decision": "needs_changes", "feedback_text": "Trao đổi thêm về chỉ định"},
                                   files={"audio": ("reply.ogg", b"OggS" + b"a" * 20, "audio/ogg")})
    assert returned.status_code == 200, returned.text
    checklist = (await f.client.get("/api/v1/me/checklist", headers=f.actors["owner"])).json()
    task = next(item for item in checklist if item["id"] == str(item_id))
    assert task["status"] == "pending"
    assert task["evidence"]["department_review"]["feedback_text"] == "Trao đổi thêm về chỉ định"
    assert (await f.client.get(f"/api/v1/department-reviews/{item_id}/audio", headers=f.actors["owner"])).content.startswith(b"OggS")
    assert (await f.client.get(f"/api/v1/department-reviews/{item_id}/audio", headers=f.actors["other"])).status_code == 404
    again = await f.client.post(f"{path}/department-review", headers=f.actors["owner"], json={"note": "Đã bổ sung"})
    assert again.status_code == 200
    approved = await f.client.post(reply, headers=f.actors["approver"], data={"decision": "approved", "feedback_text": "Đạt"})
    assert approved.status_code == 200, approved.text
    final = (await f.client.get("/api/v1/me/checklist", headers=f.actors["owner"])).json()
    assert next(item for item in final if item["id"] == str(item_id))["status"] == "done"
