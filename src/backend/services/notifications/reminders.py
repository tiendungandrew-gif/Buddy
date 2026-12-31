"""Dịch vụ quản lý và gửi nhắc nhở thông minh (Intelligent Reminders).

Tuân thủ chính sách Anti-Spam:
- Nhắc tối đa 3 lần tăng dần: lần 1 nhắc nhẹ -> lần 2 nhấn mạnh -> lần 3 báo HR (escalation).
- Không gửi lần thứ 4.
- Tôn trọng ca làm việc (shift): giữ lại (held) nếu ngoài giờ làm việc.
- Hủy nhắc nhở nếu nhiệm vụ đã hoàn thành hoặc được bỏ qua.
"""

from datetime import UTC, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

REMINDER_TEMPLATES = {
    ("due_soon", 1): (
        "Chào {employee_name}, nhiệm vụ '{item_title}' sắp đến hạn vào {due_date}. "
        "Bạn nhớ sắp xếp thời gian hoàn thành nhé!"
    ),
    ("due_soon", 2): (
        "Nhắc nhở: Hôm nay là hạn chót của nhiệm vụ '{item_title}'. "
        "Vui lòng hoàn thành trong ngày để đảm bảo lộ trình hội nhập."
    ),
    ("overdue", 3): (
        "Cảnh báo: Nhiệm vụ '{item_title}' đã quá hạn hơn 24 giờ. "
        "Buddy đã ghi nhận và thông báo tới bộ phận phụ trách để hỗ trợ bạn."
    ),
    ("checkin", 1): (
        "Chào {employee_name}, bạn đã trải qua những ngày đầu tại bệnh viện như thế nào? "
        "Nếu có bất kỳ khó khăn gì về quy trình hay tài liệu, hãy nhắn cho Buddy nhé!"
    ),
    ("welcome", 1): (
        "Chào mừng {employee_name} đến với bệnh viện! "
        "Lộ trình onboarding của bạn đã sẵn sàng, hãy kiểm tra danh sách nhiệm vụ cần làm nhé."
    ),
}


def is_in_working_hours(shift: str, current_time: datetime, tz_name: str = "Asia/Ho_Chi_Minh") -> bool:
    """Kiểm tra thời điểm hiện tại có thuộc khung giờ làm việc của nhân viên không."""
    local_tz = ZoneInfo(tz_name)
    local_dt = current_time.astimezone(local_tz)
    local_time = local_dt.time()

    # Ca đêm: từ 20:00 tối đến 06:00 sáng
    if shift == "night":
        return local_time >= time(20, 0) or local_time <= time(6, 0)

    # Ca luân phiên: cho phép nhận tin từ 07:00 đến 21:00
    if shift == "rotating":
        return time(7, 0) <= local_time <= time(21, 0)

    # Ca hành chính (office): Thứ 2 - Thứ 7, từ 08:00 đến 17:30
    if local_dt.weekday() == 6:  # Chủ nhật
        return False
    return time(8, 0) <= local_time <= time(17, 30)


def compose_reminder_message(
    kind: str,
    attempt: int,
    employee_name: str,
    item_title: str,
    due_date: str = "",
) -> str:
    """Soạn nội dung nhắc nhở bằng template có sẵn (0đ chi phí LLM)."""
    template = REMINDER_TEMPLATES.get(
        (kind, attempt),
        REMINDER_TEMPLATES.get((kind, 1), "Nhắc nhở: Bạn có nhiệm vụ '{item_title}' cần hoàn thành.")
    )
    return template.format(
        employee_name=employee_name,
        item_title=item_title,
        due_date=due_date or "hôm nay",
    )


async def reconcile_plan_item_reminders(session: AsyncSession, now: datetime | None = None) -> None:
    """Create missing reminders and follow due-date edits on active plans."""
    current_time = now or datetime.now(UTC)
    await session.execute(text("""
        UPDATE reminders AS r SET status = 'cancelled'
        FROM plan_items AS pi
        JOIN onboarding_plans AS op ON op.id = pi.plan_id
        JOIN employees AS e ON e.id = op.employee_id
        WHERE r.plan_item_id = pi.id AND r.status IN ('scheduled', 'held')
          AND (op.status <> 'active' OR e.status NOT IN ('preboarding', 'active')
               OR pi.status IN ('done', 'skipped') OR pi.due_at IS NULL)
    """))
    await session.execute(text("""
        INSERT INTO reminders (employee_id, plan_item_id, kind, template_key, scheduled_at, attempt, status)
        SELECT op.employee_id, pi.id, stage.kind, stage.kind, pi.due_at + stage.delta,
               stage.attempt,
               CASE WHEN stage.attempt < 3 AND pi.due_at + stage.next_delta <= :now
                    THEN 'cancelled' ELSE 'scheduled' END
        FROM onboarding_plans AS op
        JOIN plan_items AS pi ON pi.plan_id = op.id
        JOIN employees AS e ON e.id = op.employee_id
        CROSS JOIN (VALUES
            (1, 'due_soon', INTERVAL '-24 hours', INTERVAL '0 hours'),
            (2, 'due_soon', INTERVAL '0 hours', INTERVAL '24 hours'),
            (3, 'overdue', INTERVAL '24 hours', INTERVAL '24 hours')
        ) AS stage(attempt, kind, delta, next_delta)
        WHERE op.status = 'active' AND e.status IN ('preboarding', 'active')
          AND pi.due_at IS NOT NULL
          AND pi.status NOT IN ('done', 'skipped')
        ON CONFLICT (plan_item_id, attempt) WHERE plan_item_id IS NOT NULL
        DO UPDATE SET
            scheduled_at = CASE WHEN reminders.status = 'sent' THEN reminders.scheduled_at
                                ELSE EXCLUDED.scheduled_at END,
            status = CASE WHEN reminders.status IN ('sent', 'failed') THEN reminders.status
                          ELSE EXCLUDED.status END,
            held_reason = CASE WHEN reminders.status = 'held' THEN NULL ELSE reminders.held_reason END
    """), {"now": current_time})


async def process_due_reminders(
    session: AsyncSession,
    now: datetime | None = None,
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> dict[str, int]:
    """Tiến trình xử lý các nhắc nhở đến hạn theo chính sách Anti-Spam & Ca làm việc."""
    current_time = now or datetime.now(UTC)

    # 1. Lấy danh sách reminder cần xử lý
    query = text("""
        SELECT
            r.id, r.employee_id, r.plan_item_id, r.kind, r.attempt, r.status,
            s.full_name AS employee_name, e.shift,
            pi.title AS item_title, pi.status AS item_status, pi.due_at, pi.topic_key,
            op.status AS plan_status, e.status AS employee_status,
            t.id AS thread_id
        FROM reminders r
        JOIN employees e ON e.id = r.employee_id
        JOIN staff s ON s.id = e.staff_id
        LEFT JOIN plan_items pi ON pi.id = r.plan_item_id
        LEFT JOIN onboarding_plans op ON op.id = pi.plan_id
        LEFT JOIN threads t ON t.employee_id = e.id
        WHERE r.status IN ('scheduled', 'held')
          AND r.scheduled_at <= :now
        ORDER BY r.scheduled_at ASC
        FOR UPDATE OF r SKIP LOCKED
    """)
    rows = (await session.execute(query, {"now": current_time})).mappings().all()

    stats = {"sent": 0, "held": 0, "cancelled": 0, "escalated": 0}

    for row in rows:
        rem_id = row["id"]
        item_status = row["item_status"]
        attempt = row["attempt"]
        shift = row["shift"] or "office"

        # Nếu nhiệm vụ đã hoàn thành hoặc bỏ qua -> hủy reminder
        if (item_status in ("done", "skipped")
                or (row["plan_item_id"] and row["plan_status"] != "active")
                or row["employee_status"] not in ("preboarding", "active")):
            await session.execute(
                text("UPDATE reminders SET status = 'cancelled' WHERE id = :id"),
                {"id": rem_id},
            )
            stats["cancelled"] += 1
            continue

        # Nếu vượt quá 3 lần nhắc -> hủy, không gửi lần 4
        if attempt > 3:
            await session.execute(
                text("UPDATE reminders SET status = 'cancelled' WHERE id = :id"),
                {"id": rem_id},
            )
            stats["cancelled"] += 1
            continue

        # Khi cron bị trễ, chỉ gửi mốc nhắc mới nhất, không dồn nhiều tin cùng lúc.
        due_at = row["due_at"]
        if due_at and ((attempt == 1 and current_time >= due_at)
                       or (attempt == 2 and current_time >= due_at + timedelta(hours=24))):
            await session.execute(text("UPDATE reminders SET status = 'cancelled' WHERE id = :id"), {"id": rem_id})
            stats["cancelled"] += 1
            continue

        # Kiểm tra ca làm việc
        if not is_in_working_hours(shift, current_time, tz_name=tz_name):
            await session.execute(
                text("UPDATE reminders SET status = 'held', held_reason = 'outside_shift' WHERE id = :id"),
                {"id": rem_id},
            )
            stats["held"] += 1
            continue

        # Soạn nội dung tin nhắn
        due_date_str = row["due_at"].strftime("%d/%m/%Y") if row["due_at"] else ""
        content = compose_reminder_message(
            kind=row["kind"],
            attempt=attempt,
            employee_name=row["employee_name"],
            item_title=row["item_title"] or "Nhiệm vụ hội nhập",
            due_date=due_date_str,
        )

        # Lấy hoặc tạo thread_id
        thread_id = row["thread_id"]
        if not thread_id:
            thread_id = uuid4()
            created = await session.execute(
                text("""INSERT INTO threads (id, employee_id) VALUES (:id, :employee_id)
                        ON CONFLICT (employee_id) DO UPDATE SET employee_id = EXCLUDED.employee_id
                        RETURNING id"""),
                {"id": thread_id, "employee_id": row["employee_id"]},
            )
            thread_id = created.scalar_one()

        # Gửi tin nhắn vào khung chat Buddy
        await session.execute(
            text("""
                INSERT INTO messages (thread_id, role, content, intent, model, model_tier)
                VALUES (:thread_id, 'assistant', :content, 'reminder', 'template', 'small')
            """),
            {"thread_id": thread_id, "content": content},
        )

        # Cập nhật trạng thái reminder thành 'sent'
        await session.execute(
            text("UPDATE reminders SET status = 'sent', sent_at = :sent_at WHERE id = :id"),
            {"id": rem_id, "sent_at": current_time},
        )
        stats["sent"] += 1

        # Nếu là lần 3 (overdue) -> Leo thang báo HR (Escalation)
        if attempt == 3:
            question_text = (
                f"Nhân viên {row['employee_name']} trễ hạn nhiệm vụ: {row['item_title'] or 'Nhiệm vụ'} "
                f"(Quá hạn 24 giờ)"
            )
            await session.execute(
                text("""
                    INSERT INTO escalations (employee_id, thread_id, question, topic_key, sensitivity, status)
                    VALUES (:employee_id, :thread_id, :question, :topic_key, 'normal', 'open')
                """),
                {
                    "employee_id": row["employee_id"],
                    "thread_id": thread_id,
                    "question": question_text,
                    "topic_key": row["topic_key"],
                },
            )
            stats["escalated"] += 1

    await session.commit()
    return stats
