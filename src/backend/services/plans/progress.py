"""Tiến độ học tập của một lộ trình: học xong bao nhiêu phần, và hiểu tới đâu.

Thuần, không DB không LLM (cùng kiểu `risk_detector`): nhân viên và HR gọi cùng một hàm nên hai
bên không bao giờ nói hai con số khác nhau. Dữ liệu đã có sẵn trong `plan_items.evidence` do
luồng đọc tài liệu và bài ôn tập ghi lại — không thêm bảng, không thêm cột.

Mức hội nhập có hai nửa, đúng như cách luồng học được dựng:
  - `coverage`: đã đóng bao nhiêu việc thuộc nhóm đào tạo và nhóm quy trình (phần "training").
  - `accuracy`: trả lời đúng bao nhiêu câu trong các bài ôn tập (phần "kiến thức").

Chưa làm bài nào thì `accuracy` là None và `basis='coverage_only'`: nói thẳng là chưa đo được
phần hiểu, thay vì lấy riêng coverage làm điểm hội nhập rồi coi như đã kiểm tra kiến thức. Một
người tích xong mọi việc mà chưa trả lời câu nào thì chưa có căn cứ nào nói họ đã nắm quy trình.
"""

from collections.abc import Iterable
from typing import Any

from backend.services.plans.guidance import GROUP_LABELS, group_of, has_source

# Hai nhóm việc mang nội dung phải học (`plan_guidance._GROUP_RULES`). Giấy tờ hành nghề, phiếu
# cấp quyền và việc gặp người không nằm ở đây: chúng là thủ tục, đã có luồng riêng.
LEARNING_GROUPS = ("dao-tao", "kien-thuc-quy-trinh")
READING_GROUP = "kien-thuc-quy-trinh"

# Đóng việc mà không trả lời đúng thì chưa phải hiểu, nên phần hiểu có trọng số thấp hơn nhưng
# không nhỏ: 40% đủ để một người tích hết việc mà sai quiz không đạt mức "sẵn sàng".
COVERAGE_WEIGHT = 0.6
ACCURACY_WEIGHT = 0.4
READY_SCORE = 80
ON_TRACK_SCORE = 50
CLOSED = ("done", "skipped")


def is_learning(item: dict[str, Any]) -> bool:
    """Việc học: nhóm đào tạo, tập huấn và nhóm quy định, quy trình phải nắm."""
    return group_of(item) in LEARNING_GROUPS


def _percent(part: int, whole: int) -> int:
    return round(100 * part / whole) if whole else 0


def _graded(evidence: dict[str, Any]) -> tuple[int, int] | None:
    """Một lượt làm bài đã được chấm: (số câu đúng, tổng số câu).

    Lượt chuyển người phụ trách vì tài liệu không đủ nội dung (`start_learning_quiz`) không có
    `score`, nên nó không phải một lượt đã chấm — không tính vào phần hiểu.
    """
    result = evidence.get("learning_quiz_result") or {}
    score, total = result.get("score"), result.get("total")
    if isinstance(score, int) and isinstance(total, int) and total > 0:
        return min(max(score, 0), total), total
    return None


def learning_progress(items: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Tiến độ học tập suy từ chính các mục lộ trình, kèm danh sách mục đang cần người kèm.

    `items` là các dòng checklist như `repositories/onboarding.list_checklist` trả về (hoặc
    `EmployeeDetail.checklist`). Nhận dict thô, không nhận model, để HR và nhân viên dùng chung.
    """
    learning = [item for item in items if is_learning(item)]
    total = len(learning)
    done = sum(1 for item in learning if item.get("status") in CLOSED)
    overdue = sum(1 for item in learning if item.get("overdue"))

    # Chỉ mục có văn bản nguồn mới có gì để đọc; mục không nguồn vào bài ôn tập luôn
    # (`plan_guidance.surface_of`), nên đếm chúng vào mẫu số đọc là tạo một phần việc không tồn tại.
    reading_total = sum(1 for item in learning
                        if group_of(item) == READING_GROUP and has_source(item))
    reading_done = 0
    quiz_passed = quiz_attempted = quiz_attempts = 0
    correct_answers = answered_questions = 0
    needs_support: list[dict[str, str]] = []

    for item in learning:
        evidence = item.get("evidence") or {}
        if evidence.get("reading_receipt"):
            reading_done += 1
        quiz_attempts += int(evidence.get("learning_quiz_attempts") or 0)
        graded = _graded(evidence)
        if graded is not None:
            quiz_attempted += 1
            correct_answers += graded[0]
            answered_questions += graded[1]
        decision = (evidence.get("learning_quiz_result") or {}).get("decision")
        if decision == "passed":
            quiz_passed += 1
        # Điểm nghẽn của luồng học: hết lượt tự ôn, hoặc quá hạn. Cả hai đều cần người kèm,
        # nên chúng đi cùng một danh sách thay vì hai chỗ HR phải nhớ mở.
        if decision == "manual_review":
            needs_support.append({"item_id": str(item.get("id")), "title": str(item.get("title") or ""),
                                  "group": GROUP_LABELS.get(group_of(item), ""),
                                  "reason": "Hết lượt tự ôn, đã chuyển người phụ trách kèm và đánh giá"})
        elif item.get("overdue"):
            needs_support.append({"item_id": str(item.get("id")), "title": str(item.get("title") or ""),
                                  "group": GROUP_LABELS.get(group_of(item), ""),
                                  "reason": "Quá hạn, chưa hoàn thành"})

    coverage_percent = _percent(done, total)
    accuracy_percent = _percent(correct_answers, answered_questions) if answered_questions else None

    if not total:
        basis, score = "no_data", 0
    elif accuracy_percent is None:
        basis, score = "coverage_only", coverage_percent
    else:
        basis = "full"
        score = round(COVERAGE_WEIGHT * coverage_percent + ACCURACY_WEIGHT * accuracy_percent)

    level, reason = _verdict(basis, score, coverage_percent, accuracy_percent, needs_support)
    return {
        "total": total, "done": done, "overdue": overdue,
        "reading_done": reading_done, "reading_total": reading_total,
        "quiz_passed": quiz_passed, "quiz_attempted": quiz_attempted, "quiz_attempts": quiz_attempts,
        "correct_answers": correct_answers, "answered_questions": answered_questions,
        "coverage_percent": coverage_percent, "accuracy_percent": accuracy_percent,
        "score": score, "basis": basis, "level": level, "reason": reason,
        "needs_support": needs_support,
    }


def _verdict(
    basis: str, score: int, coverage: int, accuracy: int | None, needs_support: list[dict[str, str]],
) -> tuple[str, str]:
    """Mức hội nhập và một câu nói rõ căn cứ. Không có việc học thì nói là chưa có, không cho 0%."""
    if basis == "no_data":
        return "no_data", "Lộ trình chưa có việc đào tạo hoặc quy trình nào để đánh giá."
    if needs_support:
        return "needs_support", (
            f"Đã học xong {coverage}% phần nội dung nhưng còn {len(needs_support)} việc cần người kèm."
        )
    if basis == "coverage_only":
        return ("on_track" if coverage else "needs_support"), (
            f"Đã học xong {coverage}% phần nội dung. Chưa làm bài ôn tập nào nên chưa đo được mức hiểu."
        )
    measured = f"Đã học xong {coverage}% phần nội dung, trả lời đúng {accuracy}% câu ôn tập."
    if coverage >= 100 and score >= READY_SCORE:
        return "ready", f"{measured} Đủ căn cứ cho mức sẵn sàng."
    if score >= ON_TRACK_SCORE:
        return "on_track", measured
    return "needs_support", f"{measured} Mức này cần người hướng dẫn kèm thêm."
