from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.api.controllers import employee as controller
from backend.api.routes import employee as routes
from backend.exceptions import InvalidInputError
from backend.models.api import LearningQuizSubmit
from backend.models.auth import AuthenticatedUser, ChecklistItem, EvidenceSubmission
from backend.services.plans import assessment as learning_assessment


def _item(item_id):
    return {"id": item_id, "title": "Định hướng hồ sơ y tế của đơn vị",
            "description": "Tìm hiểu cách quản lý và cập nhật hồ sơ bệnh án.",
            "phase": "week1", "status": "pending", "verify_by": "self", "action_type": "check",
            "rationale": None, "evidence": None}


def _user():
    return AuthenticatedUser(user_id=uuid4(), employee_id=uuid4(), role="employee", email="a@example.test")


def _draft(document_id, quote="Cập nhật hồ sơ theo quy trình của đơn vị."):
    return learning_assessment.QuizDraft(questions=[learning_assessment.QuizQuestionDraft(
        question=f"Câu hỏi về hồ sơ y tế số {index + 1}?",
        choices=["Kiểm tra trước khi cập nhật", "Bỏ qua đối chiếu", "Xóa lịch sử", "Chia sẻ công khai"],
        correct_index=0, explanation="Cần kiểm tra trước khi cập nhật hồ sơ.",
        source_document_id=document_id, source_quote=quote,
    ) for index in range(3)])


def test_only_guided_learning_tasks_use_quiz():
    guided = _item(uuid4())
    assert learning_assessment.is_guided_learning(guided)
    # Đào tạo mà có người xác nhận thì bằng chứng là biên bản/chứng nhận của đơn vị đào tạo,
    # không phải quiz tự làm (xem bảng nhóm việc ở `plan_guidance`).
    assert not learning_assessment.is_guided_learning({**guided, "title": "Hoàn thành đào tạo an toàn người bệnh",
                                                       "action_type": "evidence", "verify_by": "approver"})
    assert learning_assessment.is_guided_learning({**guided, "title": "Hoàn thành đào tạo an toàn người bệnh"})
    assert not learning_assessment.is_guided_learning({**guided, "title": "Nộp bằng đại học"})


@pytest.mark.asyncio
async def test_self_completion_cannot_bypass_quiz(monkeypatch):
    """Không còn đường đóng mục tay không, và đường ghi lại việc đã làm cũng không vượt được quiz."""
    item_id = uuid4()
    monkeypatch.setattr(controller, "get_checklist_item", AsyncMock(return_value=_item(item_id)))
    submit = AsyncMock()
    monkeypatch.setattr(controller, "submit_item_evidence", submit)
    with pytest.raises(InvalidInputError):
        await controller.submit_evidence(
            None, _user(), item_id,
            EvidenceSubmission(note="Đã tìm hiểu xong hồ sơ bệnh án của đơn vị hôm nay"),
        )
    submit.assert_not_awaited()


@pytest.mark.asyncio
async def test_quiz_generation_rejects_unquoted_source(monkeypatch):
    document_id = uuid4()
    chain = AsyncMock()
    chain.ainvoke.return_value = _draft(document_id, quote="Câu không tồn tại trong tài liệu.")
    monkeypatch.setattr(learning_assessment, "structured", lambda *_: chain)
    monkeypatch.setattr(learning_assessment, "get_llm", lambda *_: object())
    source = {"document_id": document_id, "title": "Quy trình", "version": "1",
              "content": "Cập nhật hồ sơ theo quy trình của đơn vị."}
    assert not (await learning_assessment.generate_quiz(_item(uuid4()), [source])).questions


@pytest.mark.asyncio
async def test_quiz_generation_accepts_three_grounded_questions(monkeypatch):
    document_id = uuid4()
    chain = AsyncMock()
    chain.ainvoke.return_value = _draft(document_id)
    monkeypatch.setattr(learning_assessment, "structured", lambda *_: chain)
    monkeypatch.setattr(learning_assessment, "get_llm", lambda *_: object())
    source = {"document_id": document_id, "title": "Quy trình", "version": "1",
              "content": "Cập nhật hồ sơ theo quy trình của đơn vị."}
    quiz = await learning_assessment.generate_quiz(_item(uuid4()), [source])
    assert len(quiz.questions) == 3


@pytest.mark.asyncio
async def test_quiz_keeps_three_grounded_candidates_when_some_are_bad(monkeypatch):
    """Một câu trích sai hay sai dạng không được làm rỗng cả quiz khi vẫn còn đủ 3 câu tốt."""
    document_id = uuid4()
    good = _draft(document_id, quote="“Cập nhật hồ sơ theo quy trình của đơn vị…”").questions
    unquoted = good[0].model_copy(update={"question": "Câu hỏi không có căn cứ nào?", "source_quote": "Câu bịa ra."})
    five_choices = good[0].model_copy(update={"question": "Câu hỏi có năm lựa chọn?", "choices": list("abcde")})
    chain = AsyncMock()
    chain.ainvoke.return_value = learning_assessment.QuizDraft(questions=[unquoted, five_choices, *good])
    monkeypatch.setattr(learning_assessment, "structured", lambda *_: chain)
    monkeypatch.setattr(learning_assessment, "get_llm", lambda *_: object())
    source = {"document_id": document_id, "title": "Quy trình", "version": "1",
              "content": "Cập nhật hồ sơ theo quy trình của đơn vị."}
    quiz = await learning_assessment.generate_quiz(_item(uuid4()), [source])
    assert [question.question for question in quiz.questions] == [question.question for question in good]


@pytest.mark.asyncio
async def test_no_source_routes_task_to_human_without_written_answer(monkeypatch):
    item_id = uuid4()
    user = _user()
    monkeypatch.setattr(routes.onboarding, "get_checklist_item", AsyncMock(return_value=_item(item_id)))
    monkeypatch.setattr(routes.onboarding, "get_learning_quiz", AsyncMock(return_value=None))
    monkeypatch.setattr(routes, "_learning_sources", AsyncMock(return_value=[]))
    save = AsyncMock(return_value={**_item(item_id), "status": "waiting_approval"})
    monkeypatch.setattr(routes.onboarding, "record_learning_quiz_result", save)
    response = await routes.start_learning_quiz(item_id, user, None)
    assert response.status == "manual_review"
    assert save.await_args.args[2]["learning_quiz_result"]["decision"] == "manual_review"


@pytest.mark.asyncio
async def test_quiz_start_hides_answer_key(monkeypatch):
    item_id, document_id = uuid4(), uuid4()
    user = _user()
    source = {"document_id": document_id, "title": "Quy trình", "version": "1",
              "content": "Cập nhật hồ sơ theo quy trình của đơn vị."}
    monkeypatch.setattr(routes.onboarding, "get_checklist_item", AsyncMock(return_value=_item(item_id)))
    monkeypatch.setattr(routes.onboarding, "get_learning_quiz", AsyncMock(return_value=None))
    monkeypatch.setattr(routes, "_learning_sources", AsyncMock(return_value=[source]))
    monkeypatch.setattr(routes, "generate_quiz", AsyncMock(return_value=_draft(document_id)))
    save = AsyncMock(return_value=True)
    monkeypatch.setattr(routes.onboarding, "save_learning_quiz", save)
    response = await routes.start_learning_quiz(item_id, user, None)
    assert response.status == "quiz"
    assert "correct_index" not in str(response.model_dump())
    assert save.await_args.args[2]["learning_quiz_private"]["answers"][0]["correct_index"] == 0


@pytest.mark.asyncio
async def test_quiz_submit_uses_saved_key_and_can_retry(monkeypatch):
    item_id, quiz_id = uuid4(), uuid4()
    user = _user()
    monkeypatch.setattr(routes.onboarding, "get_checklist_item", AsyncMock(return_value=_item(item_id)))
    monkeypatch.setattr(routes.onboarding, "get_learning_quiz", AsyncMock(return_value={
        "quiz": {"id": str(quiz_id), "sources": []},
        "answer_key": {"id": str(quiz_id), "answers": [
            {"correct_index": 0, "explanation": "Giải thích từ nguồn", "source_quote": "Câu trích từ nguồn",
             "source_document_id": str(uuid4())} for _ in range(3)
        ]},
    }))
    save = AsyncMock(return_value=_item(item_id))
    monkeypatch.setattr(routes.onboarding, "record_learning_quiz_result", save)
    response = await routes.submit_learning_quiz(
        item_id, LearningQuizSubmit(quiz_id=quiz_id, answers=[0, 1, 0]), user, None,
    )
    assert response.status == "retry"
    assert response.score == 2
    assert save.await_args.args[2]["learning_quiz_result"]["decision"] == "retry"


@pytest.mark.asyncio
async def test_three_correct_answers_record_pass(monkeypatch):
    item_id, quiz_id = uuid4(), uuid4()
    monkeypatch.setattr(routes.onboarding, "get_checklist_item", AsyncMock(return_value=_item(item_id)))
    monkeypatch.setattr(routes.onboarding, "get_learning_quiz", AsyncMock(return_value={
        "quiz": {"id": str(quiz_id), "sources": []},
        "answer_key": {"id": str(quiz_id), "answers": [
            {"correct_index": index, "explanation": "Giải thích từ nguồn", "source_quote": "Câu trích từ nguồn",
             "source_document_id": str(uuid4())} for index in range(3)
        ]},
    }))
    save = AsyncMock(return_value={**_item(item_id), "status": "done"})
    monkeypatch.setattr(routes.onboarding, "record_learning_quiz_result", save)
    response = await routes.submit_learning_quiz(
        item_id, LearningQuizSubmit(quiz_id=quiz_id, answers=[0, 1, 2]), _user(), None,
    )
    assert response.status == "passed"
    assert response.item.status == "done"
    assert save.await_args.args[2]["learning_quiz_result"]["decision"] == "passed"


@pytest.mark.asyncio
async def test_quiz_submit_rejects_another_quiz_id(monkeypatch):
    item_id = uuid4()
    monkeypatch.setattr(routes.onboarding, "get_checklist_item", AsyncMock(return_value=_item(item_id)))
    monkeypatch.setattr(routes.onboarding, "get_learning_quiz", AsyncMock(return_value={
        "answer_key": {"id": str(uuid4()), "answers": []},
    }))
    save = AsyncMock()
    monkeypatch.setattr(routes.onboarding, "record_learning_quiz_result", save)
    with pytest.raises(InvalidInputError):
        await routes.submit_learning_quiz(
            item_id, LearningQuizSubmit(quiz_id=uuid4(), answers=[0, 0, 0]), _user(), None,
        )
    save.assert_not_awaited()


def test_checklist_response_never_exposes_private_answer_key():
    item = ChecklistItem.model_validate({**_item(uuid4()), "evidence": {
        "learning_quiz": {"questions": []}, "learning_quiz_private": {"answers": [0, 1, 2]},
    }})
    assert "learning_quiz_private" not in item.model_dump_json()


@pytest.mark.asyncio
async def test_a_wrong_attempt_burns_the_quiz_and_attempts_run_out(monkeypatch):
    """Trả về đáp án đúng để học, nên bộ câu hỏi đó phải hết hiệu lực và số lượt phải có trần.

    Nếu không, người làm sai một lần rồi làm lại đúng bộ cũ với đáp án vừa được cho — "ép học"
    thành bấm hai lần.
    """
    item_id, quiz_id = uuid4(), uuid4()
    key = {"id": str(quiz_id), "answers": [
        {"correct_index": 0, "explanation": "Giải thích từ nguồn", "source_quote": "Câu trích từ nguồn",
         "source_document_id": str(uuid4())} for _ in range(3)]}
    monkeypatch.setattr(routes.onboarding, "get_learning_quiz",
                        AsyncMock(return_value={"quiz": {"id": str(quiz_id), "sources": []}, "answer_key": key}))
    save = AsyncMock(return_value=_item(item_id))
    monkeypatch.setattr(routes.onboarding, "record_learning_quiz_result", save)

    decisions = []
    for attempt in range(1, learning_assessment.MAX_QUIZ_ATTEMPTS + 1):
        monkeypatch.setattr(routes.onboarding, "get_checklist_item", AsyncMock(
            return_value={**_item(item_id), "evidence": {"learning_quiz_attempts": attempt - 1}}))
        response = await routes.submit_learning_quiz(
            item_id, LearningQuizSubmit(quiz_id=quiz_id, answers=[1, 1, 1]), _user(), None,
        )
        decisions.append(response.status)
        assert save.await_args.args[2]["learning_quiz_attempts"] == attempt

    assert decisions[:-1] == ["retry"] * (learning_assessment.MAX_QUIZ_ATTEMPTS - 1)
    assert decisions[-1] == "manual_review"  # hết lượt: người phụ trách kèm, không thử lại mãi
