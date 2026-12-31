"""Tiến độ học tập và mức hội nhập — thuần, không DB (spec: phần 6 Training & Learning)."""

from backend.services.plans.progress import is_learning, learning_progress

SOURCE = {"requirement_source": {"document_id": "doc-1", "quote": "Câu trích từ tài liệu."}}


def item(**overrides):
    base = {"id": "11111111-1111-1111-1111-111111111111", "title": "Đọc nội quy lao động",
            "action_type": "check", "verify_by": "self", "status": "pending",
            "description": "", "overdue": False, "rationale": SOURCE, "evidence": None}
    return {**base, **overrides}


def quiz_evidence(score, total=3, decision="passed", attempts=1, **extra):
    return {"learning_quiz_attempts": attempts,
            "learning_quiz_result": {"decision": decision, "score": score, "total": total,
                                     "attempts": attempts, "evaluated_at": "2026-10-10T00:00:00Z"},
            **extra}


def test_only_training_and_process_items_count_as_learning():
    assert is_learning(item(title="Đọc nội quy lao động"))
    assert is_learning(item(title="Hoàn thành đào tạo an toàn"))
    # Thủ tục và giấy tờ có luồng riêng, không được kéo vào mức hội nhập.
    assert not is_learning(item(title="Nộp bản gốc chứng chỉ hành nghề", action_type="upload"))
    assert not is_learning(item(title="Xin tài khoản HIS", action_type="form"))
    assert not is_learning(item(title="Gặp điều dưỡng trưởng khoa"))


def test_no_learning_item_says_so_instead_of_scoring_zero():
    progress = learning_progress([item(title="Xin tài khoản HIS", action_type="form")])
    assert progress["level"] == "no_data"
    assert progress["basis"] == "no_data"
    assert progress["total"] == 0


def test_closing_every_task_without_a_quiz_is_not_a_measured_understanding():
    """Tích hết việc nhưng chưa trả lời câu nào: chưa có căn cứ nói đã nắm quy trình."""
    progress = learning_progress([
        item(status="done", evidence={"reading_receipt": {"document_id": "doc-1", "progress": 100}}),
        item(title="Hoàn thành đào tạo an toàn", status="done", rationale=None),
    ])
    assert progress["coverage_percent"] == 100
    assert progress["accuracy_percent"] is None
    assert progress["basis"] == "coverage_only"
    assert progress["level"] == "on_track"  # không phải "ready": phần hiểu chưa đo được
    assert "chưa đo được mức hiểu" in progress["reason"]


def test_score_blends_coverage_and_quiz_accuracy():
    progress = learning_progress([
        item(status="done", evidence=quiz_evidence(3)),
        item(title="Hoàn thành đào tạo an toàn", status="done", rationale=None,
             evidence=quiz_evidence(3)),
    ])
    assert progress["basis"] == "full"
    assert (progress["coverage_percent"], progress["accuracy_percent"]) == (100, 100)
    assert progress["score"] == 100
    assert progress["level"] == "ready"
    assert (progress["quiz_passed"], progress["quiz_attempted"]) == (2, 2)
    assert (progress["correct_answers"], progress["answered_questions"]) == (6, 6)


def test_full_coverage_with_weak_answers_never_reaches_ready():
    """0.6*100 + 0.4*33 = 73: đóng hết việc mà sai quiz thì không phải sẵn sàng."""
    progress = learning_progress([item(status="done", evidence=quiz_evidence(1))])
    assert progress["accuracy_percent"] == 33
    assert progress["score"] == 73
    assert progress["level"] == "on_track"


def test_out_of_attempts_and_overdue_items_become_the_support_list():
    progress = learning_progress([
        item(id="a", status="in_progress", evidence=quiz_evidence(1, decision="manual_review", attempts=3)),
        item(id="b", title="Hoàn thành đào tạo an toàn", rationale=None, overdue=True),
        item(id="c", status="done", evidence=quiz_evidence(3)),
    ])
    assert [entry["item_id"] for entry in progress["needs_support"]] == ["a", "b"]
    assert progress["level"] == "needs_support"
    assert progress["overdue"] == 1


def test_reading_denominator_counts_only_items_that_have_a_document():
    """Mục không có văn bản nguồn vào bài ôn tập luôn, nên nó không phải một việc đọc còn thiếu."""
    progress = learning_progress([
        item(id="a", evidence={"reading_receipt": {"document_id": "doc-1", "progress": 100}}),
        item(id="b"),
        item(id="c", title="Làm quen hệ thống hồ sơ bệnh án", rationale=None),
    ])
    assert (progress["reading_done"], progress["reading_total"]) == (1, 2)


def test_manual_review_without_a_score_is_not_counted_as_an_answered_quiz():
    """Tài liệu không đủ nội dung để tạo quiz: chuyển người kèm, không có điểm nào để đo."""
    progress = learning_progress([item(evidence={
        "learning_quiz_result": {"decision": "manual_review", "feedback": "Tài liệu chưa đủ nội dung",
                                 "evaluated_at": "2026-10-10T00:00:00Z"}})])
    assert progress["answered_questions"] == 0
    assert progress["accuracy_percent"] is None
    assert progress["quiz_attempted"] == 0
    assert progress["needs_support"][0]["reason"].startswith("Hết lượt tự ôn")
