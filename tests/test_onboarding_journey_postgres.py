"""One real PostgreSQL journey from Excel intake to HR completion; rolls back all test data.

No external AI/IT service is simulated as successful: intake explicitly uses requirements-only,
IT/LMS results are human confirmations, and credential evidence is synthetic manual evidence.
"""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.controllers import intake
from backend.api.routes import credentials
from backend.services.notifications import welcome as welcome_email
from tests.test_credentials_postgres import workflow  # noqa: F401 - shared rollback fixture
from tests.test_intake.builders import roster_row, xlsx

pytestmark = pytest.mark.asyncio


async def test_roster_to_completed_onboarding(workflow, monkeypatch):  # noqa: F811 - imported pytest fixture
    f = workflow
    async def skip_auto_verification(*_args):
        pass

    monkeypatch.setattr(credentials, "process_document", skip_auto_verification)

    # Email chào mừng mở một kết nối riêng (`Session()`), nên nó không thấy dữ liệu của phiên
    # rollback này và báo "chưa được tạo trong lô". Dịch vụ ngoài không được giả lập là gửi thành
    # công — trả về đúng trạng thái "chưa cấu hình", như khi chạy dev không có SMTP.
    async def no_welcome_email(*_args, **_kwargs):
        return "not_configured", "Không gửi email trong test", None

    monkeypatch.setattr(welcome_email, "send_for_item", no_welcome_email)
    department = f"Khoa E2E {uuid4().hex[:8]}"
    set_id = uuid4()
    await f.conn.execute(text("INSERT INTO topics(key,name) VALUES ('tai-khoan-quyen','Cấp quyền') ON CONFLICT DO NOTHING"))
    await f.conn.execute(text("""
        INSERT INTO requirement_sets(id,name,position,department) VALUES (:id,'E2E','Bác sĩ',:department)
    """), {"id": set_id, "department": department})
    for key, verify, topic in [('read', 'self', None), ('access', 'approver', 'tai-khoan-quyen'),
                               ('evidence', 'approver', None), ('license', 'approver', None),
                               ('course', 'system', None)]:
        # `offset_days` là bắt buộc theo CHECK `requirement_deadline`: một yêu cầu có hạn theo
        # ngày HOẶC theo sự kiện, không được thiếu cả hai.
        await f.conn.execute(text("""
            INSERT INTO requirement_items(set_id,key,title,phase,verify_by,topic_key,offset_days)
            VALUES (:set,:key,:key,'day1',:verify,:topic,1)
        """), {"set": set_id, "key": key, "verify": verify, "topic": topic})

    process = intake.process_batch

    async def process_in_test(batch_id):
        await process(batch_id, session_factory=lambda: AsyncSession(
            bind=f.conn, join_transaction_mode="create_savepoint", expire_on_commit=False))

    monkeypatch.setattr(intake, "process_batch", process_in_test)
    email = f"journey-{uuid4().hex[:8]}@example.com"
    roster = xlsx([roster_row(**{"Họ tên": "Nguyễn Minh An", "Email cá nhân": email, "File CV": "",
                                 "Vị trí": "Bác sĩ", "Phòng ban": department, "Email quản lý": ""})])
    response = await f.client.post("/api/v1/hr/intake-batches", headers=f.actors['hr'],
                                   files={'roster': ('journey.xlsx', roster)})
    assert response.status_code == 202, response.text
    batch_id = response.json()['batch_id']
    batch = (await f.client.get(f"/api/v1/hr/intake-batches/{batch_id}", headers=f.actors['hr'])).json()
    assert batch['status'] == 'ready' and len(batch['items'][0]['draft_items']) == 5
    response = await f.client.post(f"/api/v1/hr/intake-batches/{batch_id}/commit", headers=f.actors['hr'])
    assert response.status_code == 200, response.text
    created = response.json()[0]
    assert created['status'] == 'created', response.text
    response = await f.client.post('/api/v1/auth/login', json={
        'email': created['login_email'], 'password': created['initial_password']})
    assert response.status_code == 200, response.text
    assert response.json()['first_login'] is True
    again = await f.client.post('/api/v1/auth/login', json={
        'email': created['login_email'], 'password': created['initial_password']})
    assert again.json()['first_login'] is False
    f.actors['owner'] = {'Authorization': f"Bearer {f.client.cookies['access_token']}"}
    f.actors['owner_id'] = UUID(created['employee_id'])
    assert (await f.client.get('/api/v1/me')).json()['consent_at'] is None
    assert (await f.client.post('/api/v1/me/start')).json()['status'] == 'active'
    details = (await f.client.get(f"/api/v1/hr/employees/{created['employee_id']}", headers=f.actors['hr'])).json()
    assert details['login_email'] == created['login_email']
    assert details['account_active'] is True
    assert details['last_login_at'] is not None
    plan = details['plan_id']
    items = {item['title']: item['id'] for item in details['checklist']}
    finish_path = f"/api/v1/hr/employees/{created['employee_id']}/complete"
    assert (await f.client.post(finish_path, headers=f.actors['hr'], json={'reason': 'Test completion'})).status_code == 409
    photo_item = items['Bổ sung ảnh thẻ nhân viên']
    assert (await f.client.get('/api/v1/me/photo')).status_code == 404
    response = await f.client.post(f'/api/v1/me/checklist/{photo_item}/photo',
                                   files={'photo': ('portrait.png', f.image, 'image/png')})
    assert response.status_code == 200 and response.json()['status'] == 'done', response.text
    assert (await f.client.get('/api/v1/me/photo')).content.startswith(b'\xff\xd8')

    async def hr_item(name, **payload):
        return await f.client.patch(f"/api/v1/hr/plans/{plan}/items/{items[name]}", headers=f.actors['hr'], json=payload)

    # ONB-01/02/03: HR thêm một việc ngoài bộ yêu cầu, sửa mô tả của nó, rồi rút lại.
    # Lộ trình trở về đúng 5 mục yêu cầu + ảnh thẻ, nên các bước sau không bị lệch số.
    extra = await f.client.post(f"/api/v1/hr/plans/{plan}/items", headers=f.actors['hr'], json={
        'title': 'Bàn giao chìa khoá tủ thuốc', 'phase': 'week1', 'verify_by': 'approver',
        'reason': 'Khoa yêu cầu riêng cho ca trực đêm, chưa có trong bộ yêu cầu chuẩn.'})
    assert extra.status_code == 201, extra.text
    extra_id = extra.json()['id']
    mine = {item['id']: item for item in (await f.client.get('/api/v1/me/checklist')).json()}
    # Server suy `action_type`: việc có người xác nhận mở khu nộp minh chứng, không phải ô tự tích.
    assert mine[extra_id]['origin'] == 'hr' and mine[extra_id]['action_type'] == 'evidence'
    described = await f.client.patch(f"/api/v1/hr/plans/{plan}/items/{extra_id}", headers=f.actors['hr'],
                                     json={'description': 'B1. Nhận chìa khoá\nB2. Ký biên bản bàn giao'})
    assert described.status_code == 200, described.text
    assert described.json()['description'].startswith('B1.')
    # Mục phủ yêu cầu bắt buộc giữ tiêu đề chuẩn của bộ yêu cầu, nhưng nhận được mô tả riêng.
    assert (await hr_item('read', title='Đổi tên mục bắt buộc')).status_code == 409
    assert (await hr_item('read', description='Đọc bản hiện hành trên cổng nội bộ.')).status_code == 200
    assert (await f.client.delete(f"/api/v1/hr/plans/{plan}/items/{extra_id}",
                                  headers=f.actors['hr'])).status_code == 200
    assert extra_id not in {item['id'] for item in (await f.client.get('/api/v1/me/checklist')).json()}

    # Người mới không còn đường tự tích xong (PATCH đã gỡ): mục đọc đi qua đọc/quiz, ở đây HR chốt hộ.
    assert (await f.client.patch(f"/api/v1/me/checklist/{items['read']}", json={'status': 'done'})).status_code == 404
    assert (await hr_item('read', status='done', reason='Đã kiểm tra nhân viên đọc nội quy')).status_code == 200
    assert (await hr_item('evidence', status='skipped', reason='Cannot waive requirement')).status_code == 409
    access_path = f"/api/v1/me/checklist/{items['access']}/access-request"
    request = {'system': 'HIS TEST', 'permissions': 'Read test environment', 'reason': 'Synthetic onboarding'}
    assert (await f.client.post(access_path, headers=f.actors['other'], json=request)).status_code == 404
    first = (await f.client.post(access_path, json=request)).json()
    assert (await f.client.post(access_path, json=request)).json()['id'] == first['id']
    response = await f.client.post(f"/api/v1/hr/approvals/{first['id']}/decide", headers=f.actors['hr'],
                                   json={'decision': 'reject', 'reason': 'Please clarify scope'})
    assert response.status_code == 200, response.text
    second = (await f.client.post(access_path, json=request)).json()
    assert second['id'] != first['id']
    response = await f.client.post(f"/api/v1/hr/approvals/{second['id']}/decide", headers=f.actors['hr'],
                                   json={'decision': 'approve', 'reason': 'IT confirmed TEST access only'})
    assert response.status_code == 200, response.text
    assert (await f.client.get('/api/v1/me/access-requests')).json()[0]['plan_item_id'] == items['access']

    evidence_path = f"/api/v1/me/checklist/{items['evidence']}/evidence-files"
    response = await f.client.post(evidence_path, data={'note': 'Synthetic evidence'},
                                   files={'files': ('test.png', f.image, 'image/png')})
    assert response.status_code == 200, response.text
    file_id = response.json()['evidence']['files'][0]['id']
    assert (await f.client.get(f'/api/v1/evidence-files/{file_id}', headers=f.actors['hr'])).content == f.image
    assert (await hr_item('evidence', status='pending', reason='Please supplement test evidence')).status_code == 200
    response = await f.client.post(evidence_path, data={'note': 'Supplemented synthetic evidence'})
    assert response.status_code == 200, response.text
    assert (await hr_item('evidence', status='done', reason='Evidence reviewed')).status_code == 200
    assert (await hr_item('course', status='done')).status_code == 422
    assert (await hr_item('course', status='done', reason='Verified training result manually')).status_code == 200

    support = (await f.client.post('/api/v1/me/escalations', json={'question': 'Where is the test training room?'})).json()
    response = await f.client.post(f"/api/v1/hr/escalations/{support['id']}/answer", headers=f.actors['hr'],
                                   json={'answer': 'Test room 201'})
    assert response.status_code == 200, response.text
    assert (await f.client.get('/api/v1/me/escalations')).json()[0]['answer'] == 'Test room 201'
    assert not (await f.client.get('/api/v1/me/escalations', headers=f.actors['other'])).json()

    response = await f.client.put(f"/api/v1/credentials/profile/{created['employee_id']}",
        headers={**f.actors['hr'], 'Idempotency-Key': str(uuid4())}, json={
            'expected_version': 0, 'date_of_birth': '1993-04-21', 'provenance': 'HR_CHECKED', 'reason': 'Synthetic profile'})
    assert response.status_code == 200, response.text
    response = await f.client.post('/api/v1/credentials/documents',
        headers={**f.actors['owner'], 'Idempotency-Key': str(uuid4())}, json={'checklist_item_id': items['license']})
    assert response.status_code == 201, response.text
    f.doc = response.json()['id']
    await f.upload()
    await f.request('extractions', actor='owner', fields=f.fields, pages_complete=True, reason='Synthetic human confirmation')
    await f.manual()
    await f.decide()
    assert (await f.detail()).json()['checklist_item_id'] == items['license']
    checklist = (await f.client.get('/api/v1/me/checklist')).json()
    assert len(checklist) == 6 and all(item['status'] == 'done' for item in checklist)
    response = await f.client.post(finish_path, headers=f.actors['hr'], json={'reason': 'All test outcomes reviewed'})
    assert response.status_code == 200, response.text
    assert (await f.client.get('/api/v1/me')).json()['status'] == 'completed'
    assert len((await f.client.get('/api/v1/me/checklist')).json()) == 6

    await f.upload()
    assert (await f.client.get('/api/v1/me')).json()['status'] == 'active'
    assert (await f.client.post(finish_path, headers=f.actors['hr'], json={'reason': 'Must review new evidence'})).status_code == 409
