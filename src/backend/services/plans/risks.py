"""Thuật toán phát hiện nguy cơ trễ mốc hội nhập (Risk Detection Engine).

Quy tắc nghiệp vụ:
- Nhân viên có nguy cơ trễ hạn (at_risk = True) khi đã qua >= 50% thời gian hội nhập/thử việc
  nhưng tỷ lệ hoàn thành nhiệm vụ < 25%.
- Tự động cảnh báo và tạo escalation để HR can thiệp kịp thời.
- Chi phí LLM = 0đ (thuần túy tính toán số học trên database).
"""

from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import today_local


def calculate_onboarding_risk(
    days_elapsed: int,
    total_days: int,
    completed_tasks: int,
    total_tasks: int,
) -> dict[str, Any]:
    """Tính toán nguy cơ trễ hạn dựa trên tỷ lệ thời gian và công việc đã hoàn thành.

    Args:
        days_elapsed: Số ngày đã trôi qua kể từ start_date.
        total_days: Tổng số ngày thử việc/onboarding (thường là 60 ngày).
        completed_tasks: Số nhiệm vụ đã hoàn thành (status = 'done').
        total_tasks: Tổng số nhiệm vụ được giao.

    Returns:
        dict chứa:
            - time_ratio: float
            - completion_ratio: float
            - at_risk: bool
            - risk_level: 'high' | 'medium' | 'low'
            - reason: str
    """
    safe_total_days = max(total_days, 1)
    safe_days_elapsed = max(days_elapsed, 0)
    time_ratio = round(min(safe_days_elapsed / safe_total_days, 1.0), 4)

    if total_tasks <= 0:
        completion_ratio = 1.0
    else:
        safe_completed = max(min(completed_tasks, total_tasks), 0)
        completion_ratio = round(safe_completed / total_tasks, 4)

    # Tiêu chí: >= 50% thời gian nhưng hoàn thành < 25% công việc
    is_at_risk = (time_ratio >= 0.50) and (completion_ratio < 0.25)

    if is_at_risk:
        risk_level = "high" if time_ratio >= 0.75 else "medium"
        reason = (
            f"Đã trôi qua {int(time_ratio * 100)}% thời gian ({safe_days_elapsed}/{safe_total_days} ngày) "
            f"nhưng mới hoàn thành {int(completion_ratio * 100)}% nhiệm vụ ({completed_tasks}/{total_tasks})."
        )
    else:
        risk_level = "low"
        reason = "Tiến độ hội nhập bình thường."

    return {
        "days_elapsed": safe_days_elapsed,
        "total_days": safe_total_days,
        "completed_tasks": completed_tasks,
        "total_tasks": total_tasks,
        "time_ratio": time_ratio,
        "completion_ratio": completion_ratio,
        "at_risk": is_at_risk,
        "risk_level": risk_level,
        "reason": reason,
    }


async def scan_at_risk_employees(
    session: AsyncSession,
    reference_date: date | None = None,
    default_probation_days: int = 60,
) -> list[dict[str, Any]]:
    """Quét toàn bộ nhân viên đang hoạt động để phát hiện các trường hợp at_risk.

    Khi phát hiện nhân viên at_risk, tự động tạo escalation gửi tới HR.
    """
    ref_date = reference_date or today_local()

    query = text("""
        SELECT
            e.id AS employee_id,
            s.full_name AS employee_name,
            s.department,
            e.start_date,
            e.contract_type,
            op.id AS plan_id,
            COUNT(pi.id) AS total_tasks,
            COUNT(pi.id) FILTER (WHERE pi.status = 'done') AS completed_tasks,
            t.id AS thread_id
        FROM employees e
        JOIN staff s ON s.id = e.staff_id
        LEFT JOIN onboarding_plans op ON op.employee_id = e.id AND op.status = 'active'
        LEFT JOIN plan_items pi ON pi.plan_id = op.id
        LEFT JOIN threads t ON t.employee_id = e.id
        WHERE e.status IN ('active', 'preboarding')
        GROUP BY e.id, s.full_name, s.department, e.start_date, e.contract_type, op.id, t.id
    """)

    rows = (await session.execute(query)).mappings().all()
    at_risk_list: list[dict[str, Any]] = []

    for row in rows:
        start_date = row["start_date"]
        days_elapsed = (ref_date - start_date).days if start_date else 0
        total_days = default_probation_days
        total_tasks = int(row["total_tasks"] or 0)
        completed_tasks = int(row["completed_tasks"] or 0)

        risk_eval = calculate_onboarding_risk(
            days_elapsed=days_elapsed,
            total_days=total_days,
            completed_tasks=completed_tasks,
            total_tasks=total_tasks,
        )

        if risk_eval["at_risk"]:
            emp_info = {
                "employee_id": row["employee_id"],
                "employee_name": row["employee_name"],
                "department": row["department"],
                **risk_eval,
            }
            at_risk_list.append(emp_info)

            # Kiểm tra xem đã có escalation mở cho nguy cơ này chưa
            check_esc = text("""
                SELECT id FROM escalations
                WHERE employee_id = :employee_id
                  AND question LIKE '%nguy cơ trễ hạn%'
                  AND status IN ('open', 'assigned')
                LIMIT 1
            """)
            existing = (await session.execute(check_esc, {"employee_id": row["employee_id"]})).scalar_one_or_none()

            if not existing:
                question = (
                    f"Cảnh báo tiến độ hội nhập: Nhân viên {row['employee_name']} ({row['department']}) "
                    f"có nguy cơ trễ hạn. {risk_eval['reason']}"
                )
                await session.execute(
                    text("""
                        INSERT INTO escalations (employee_id, thread_id, question, topic_key, sensitivity, status)
                        VALUES (:employee_id, :thread_id, :question, NULL, 'normal', 'open')
                    """),
                    {
                        "employee_id": row["employee_id"],
                        "thread_id": row["thread_id"],
                        "question": question,
                    },
                )

    await session.commit()
    return at_risk_list
