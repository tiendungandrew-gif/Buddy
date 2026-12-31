import json

import pytest

from backend.models.intake import CapabilityProfile, DraftItem, ProposedItem, ProposedPlan
from backend.services.plans.draft import Requirement, build_draft
from backend.services.plans.personalize import generate_plan, plan_for_item

from .test_personalize import ROSTER, FakeLLM

REQUIREMENTS = [
    # Yêu cầu thật luôn kèm tài liệu nguồn (`validate` bắt buộc), nên mục đọc mở được văn bản
    # ngay trong trang.
    Requirement('read','Đọc nội quy','Đọc bản nội quy đã phát hành','day1',0,'self',owner_role='hr',
                source_document_id='doc-1',source_document_title='Nội quy lao động',
                source_quote='Đọc bản nội quy đã phát hành.'),
    Requirement('practice','Đánh giá thực hành dưới giám sát',None,'day30',30,'approver',owner_role='mentor',source_quote='Người hướng dẫn đánh giá thực hành theo mẫu đã duyệt.'),
    Requirement('course','Đào tạo an toàn',None,'week1',7,'system',owner_role='hr'),
]


@pytest.mark.asyncio
async def test_without_cv_detailed_steps_keep_required_items_and_actual_verification():
    result = await plan_for_item(small=FakeLLM(),large=FakeLLM(),roster=ROSTER,cv_text=None,requirements=REQUIREMENTS)
    items = {i['source_key']:i for i in result.draft_items}
    assert set(items)=={'read','practice','course'}
    for item in items.values():
        DraftItem.model_validate(item)
        assert '1. ' in item['description'] and '3. ' in item['description']
        assert all(label in item['description'] for label in ('Cách thực hiện:','Người phụ trách:','Hạn hoàn thành:','Làm ở đâu:','Điều kiện hoàn thành:'))
    # Hướng dẫn phải tả đúng khu thực hiện hiện ra bên dưới nó, không tả một ô tích không còn tồn tại.
    assert 'Mở văn bản ngay tại mục này' in items['read']['description']
    assert 'tự tích' not in items['read']['description']
    assert 'không đồng nghĩa đạt năng lực thực hành' in items['read']['description']
    assert 'Người có thẩm quyền' in items['practice']['description']
    assert items['practice']['verify_by']=='approver'
    assert 'Sau ngày bắt đầu 30 ngày' in items['practice']['description']
    assert 'Kết quả được hệ thống ghi nhận' in items['course']['description']


def test_prior_certificate_uses_upload_and_approver_in_detailed_instructions():
    req=Requirement('cert','Đào tạo an toàn',None,'week1',7,'system',accepts_prior_cert=True)
    proposal=ProposedItem(title='x',description='Đối chiếu chứng chỉ với người phụ trách',phase='week1',offset_days=3,
                          fulfills='cert',mode='prior_cert',reason='Đã có chứng chỉ',cv_quote='Chứng chỉ an toàn')
    draft, rejected, _=build_draft([req],'Chứng chỉ an toàn',ProposedPlan(items=[proposal]))
    assert not rejected
    assert draft[0]['action_type']=='upload' and draft[0]['verify_by']=='approver'
    assert 'Nộp đúng tài liệu' in draft[0]['description']
    assert 'Người có thẩm quyền' in draft[0]['description']


def test_long_source_keeps_completion_policy_inside_http_description_limit():
    req=Requirement('long','Đọc hướng dẫn','nguồn '*1000,'preboarding',-3,'self')
    draft,_,_=build_draft([req],None,ProposedPlan(items=[]))
    DraftItem.model_validate(draft[0])
    assert len(draft[0]['description'])<=5000
    assert 'Trước ngày bắt đầu 3 ngày' in draft[0]['description']
    assert 'Điều kiện hoàn thành:' in draft[0]['description']
    assert 'Hướng dẫn còn tiếp' in draft[0]['description']


@pytest.mark.asyncio
async def test_medical_plan_prompt_receives_approved_steps_and_verification_without_identity():
    llm=FakeLLM(ProposedPlan(items=[]))
    await generate_plan(llm,ROSTER,CapabilityProfile(),REQUIREMENTS)
    system,user=llm.calls[0]
    payload=json.loads(user.content.split('\n',1)[1])
    assert payload['yeu_cau_bat_buoc'][1]['verify_by']=='approver'
    assert payload['yeu_cau_bat_buoc'][1]['description']=='Người hướng dẫn đánh giá thực hành theo mẫu đã duyệt.'
    assert payload['yeu_cau_bat_buoc'][0]['description']=='Đọc bản nội quy đã phát hành'
    assert 'Nguyễn Văn Nam' not in user.content
    assert '3–5 bước' in system.content and 'CV/chứng chỉ tự khai không chứng minh' in system.content
