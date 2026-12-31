"""Background Scheduler Job: Định kỳ quét nhắc việc và phát hiện rủi ro trễ mốc.

Thích hợp chạy dưới dạng:
- Render Cron Job: `python -m src.backend.jobs.scheduler --once` (chạy mỗi 15 phút)
- Daemon / Background Worker: `python -m src.backend.jobs.scheduler --loop --interval 900`
"""

import argparse
import asyncio
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Đảm bảo 'src' nằm trong sys.path để import 'backend.*'
SRC_DIR = Path(__file__).resolve().parent.parent.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from sqlalchemy import text  # noqa: E402

from backend.db import Session, engine  # noqa: E402
from backend.services.notifications.reminders import process_due_reminders, reconcile_plan_item_reminders  # noqa: E402
from backend.services.plans.risks import scan_at_risk_employees  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("scheduler")


async def is_database_connected(timeout_seconds: float = 2.5) -> bool:
    """Kiểm tra nhanh kết nối cơ sở dữ liệu để tránh treo tiến trình khi Postgres chưa bật."""
    try:
        async with asyncio.timeout(timeout_seconds):
            async with Session() as session:
                await session.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.warning(
            "Cơ sở dữ liệu chưa sẵn sàng hoặc không kết nối được (%s). Bỏ qua chu kỳ quét.",
            exc,
        )
        return False


async def run_scheduler_tick(
    tz_name: str = "Asia/Ho_Chi_Minh",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Thực thi một chu kỳ quét (tick) gồm:

    1. Quét và gửi nhắc nhở đến hạn theo ca làm việc (Anti-Spam).
    2. Quét nhân viên có nguy cơ trễ mốc hội nhập (at_risk).
    """
    logger.info("Bắt đầu chu kỳ quét scheduler lúc %s", datetime.now(UTC).isoformat())
    results: dict[str, Any] = {"reminders": {}, "at_risk_count": 0}

    if dry_run:
        logger.info("[DRY-RUN] Chế độ mô phỏng: kiểm tra logic scheduler thành công.")
        results["status"] = "dry_run"
        return results

    if not await is_database_connected():
        results["status"] = "db_unavailable"
        return results

    try:
        async with Session() as session:
            await reconcile_plan_item_reminders(session)
            reminder_stats = await process_due_reminders(session, tz_name=tz_name)
            results["reminders"] = reminder_stats
            logger.info(
                "Kết quả xử lý nhắc nhở: sent=%d, held=%d, cancelled=%d, escalated=%d",
                reminder_stats["sent"],
                reminder_stats["held"],
                reminder_stats["cancelled"],
                reminder_stats["escalated"],
            )

            # 2. Quét rủi ro trễ mốc
            at_risk_employees = await scan_at_risk_employees(session)
            results["at_risk_count"] = len(at_risk_employees)
            if at_risk_employees:
                logger.warning(
                    "Phát hiện %d nhân viên có nguy cơ trễ mốc hội nhập!",
                    len(at_risk_employees),
                )
                for emp in at_risk_employees:
                    logger.warning(
                        " - [%s] %s (%s): %s",
                        emp["risk_level"].upper(),
                        emp["employee_name"],
                        emp["department"],
                        emp["reason"],
                    )
            else:
                logger.info("Không có nhân viên nào trong diện nguy cơ trễ mốc.")

    except Exception as exc:
        logger.error("Lỗi khi kết nối hoặc thực thi truy vấn scheduler: %s", exc)
        results["error"] = str(exc)

    return results


async def main():
    parser = argparse.ArgumentParser(description="Onboarding Buddy Scheduler Job")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Chạy 1 lần rồi kết thúc (dùng cho Cron Job)",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="Chạy lặp vô tận theo khoảng thời gian định kỳ",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=900,
        help="Khoảng thời gian lặp lại (giây), mặc định 900s (15 phút)",
    )
    parser.add_argument(
        "--tz",
        type=str,
        default="Asia/Ho_Chi_Minh",
        help="Múi giờ kiểm tra ca làm việc (mặc định Asia/Ho_Chi_Minh)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chạy thử nghiệm không kết nối cơ sở dữ liệu",
    )
    args = parser.parse_args()

    # Mặc định nếu không truyền gì thì coi như --once
    run_once = args.once or (not args.loop)

    try:
        if run_once:
            logger.info("Chạy scheduler ở chế độ single-run (--once)...")
            result = await run_scheduler_tick(tz_name=args.tz, dry_run=args.dry_run)
            if result.get("status") == "db_unavailable" or "error" in result:
                raise SystemExit(1)
            logger.info("Hoàn tất chu kỳ scheduler đơn lẻ.")
        else:
            logger.info("Chạy scheduler ở chế độ loop (interval = %d giây)...", args.interval)
            while True:
                await run_scheduler_tick(tz_name=args.tz, dry_run=args.dry_run)
                logger.info("Nghỉ %d giây trước chu kỳ tiếp theo...", args.interval)
                await asyncio.sleep(args.interval)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
