"""Send a new hire's welcome email after their intake row has been committed."""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth import generate_initial_password, hash_password
from backend.config import get_settings
from backend.db import unit_of_work
from backend.exceptions import NotFoundError

logger = logging.getLogger(__name__)


def _message(*, recipient: str, name: str, position: str, login: str, initial_password: str) -> EmailMessage:
    settings = get_settings()
    url = urlsplit(settings.buddy_web_url)
    if url.scheme not in {"https", "http"} or not url.netloc or url.username or url.password:
        raise ValueError("BUDDY_WEB_URL không hợp lệ")
    if url.scheme == "http" and (settings.app_env != "development" or url.hostname not in {"localhost", "127.0.0.1"}):
        raise ValueError("BUDDY_WEB_URL phải dùng HTTPS")
    msg = EmailMessage()
    msg["From"] = settings.welcome_smtp_from
    msg["To"] = recipient
    msg["Subject"] = "Chào mừng bạn đến với Buddy"
    msg.set_content(
        f"Chào {name},\n\n"
        f"Chúc mừng bạn đã trúng tuyển vị trí {position}.\n\n"
        f"Truy cập Buddy: {settings.buddy_web_url}\n"
        f"Tài khoản: {login}\n"
        f"Mật khẩu ban đầu: {initial_password}\n"
        "Vui lòng đổi ngay sau khi đăng nhập.\n\n"
        "Trân trọng,\nBộ phận Nhân sự\n",
        charset="utf-8",
    )
    return msg


def _deliver(msg: EmailMessage) -> None:
    settings = get_settings()
    context = ssl.create_default_context()
    if settings.welcome_smtp_security == "ssl":
        with smtplib.SMTP_SSL(settings.welcome_smtp_host, settings.welcome_smtp_port, timeout=15, context=context) as smtp:
            smtp.login(settings.welcome_smtp_username, settings.welcome_smtp_password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(settings.welcome_smtp_host, settings.welcome_smtp_port, timeout=15) as smtp:
            smtp.starttls(context=context)
            smtp.login(settings.welcome_smtp_username, settings.welcome_smtp_password)
            smtp.send_message(msg)


async def send_for_item(
    session: AsyncSession, *, batch_id: UUID, item_id: UUID, initial_password: str | None = None
) -> tuple[str, str | None, str | None]:
    """Return (sent | already_sent | not_configured | failed, display error, password used).

    `initial_password` là plaintext sinh lúc commit lô (mỗi người một mật khẩu riêng).
    Luồng commit truyền nó vào để email gửi đúng mật khẩu đang lưu hash trong DB.
    Luồng gửi lại không còn plaintext (server chỉ lưu bcrypt hash) nên tự sinh mật khẩu
    mới, cập nhật hash + `must_change_password` rồi mới gửi — đảm bảo mail và DB luôn khớp.
    Password mới chỉ trả về khi gửi thành công; gửi lỗi thì transaction rollback nên
    mật khẩu cũ trong DB vẫn còn hiệu lực.
    """
    settings = get_settings()
    if not all((settings.buddy_web_url, settings.welcome_smtp_host, settings.welcome_smtp_username,
                settings.welcome_smtp_password, settings.welcome_smtp_from)):
        return "not_configured", "Chưa cấu hình email chào mừng và liên kết Buddy", None
    try:
        async with unit_of_work(session):
            row = (await session.execute(text("""
                SELECT i.status, i.created_employee_id, s.full_name, s.email AS recipient,
                       e.position, u.id AS user_id, u.email AS login,
                       EXISTS (
                         SELECT 1 FROM audit_log a
                         WHERE a.action = 'welcome_email_sent' AND a.target_type = 'intake_item'
                           AND a.target_id = i.id::text
                       ) AS sent
                FROM intake_items i
                JOIN employees e ON e.id = i.created_employee_id
                JOIN staff s ON s.id = e.staff_id
                JOIN users u ON u.staff_id = s.id AND u.role = 'employee'
                WHERE i.batch_id = :batch AND i.id = :item
                FOR UPDATE OF i
            """), {"batch": batch_id, "item": item_id})).mappings().one_or_none()
            if row is None or row["status"] != "created":
                raise NotFoundError("Nhân viên chưa được tạo trong lô này")
            if row["sent"]:
                return "already_sent", None, None
            if not row["recipient"]:
                return "failed", "Dòng tuyển dụng thiếu email cá nhân", None
            password_to_send = initial_password or None
            if not password_to_send:
                # Gửi lại sau khi plaintext lúc commit đã mất: xoay mật khẩu mới.
                password_to_send = generate_initial_password()
                password_hash = await asyncio.to_thread(hash_password, password_to_send)  # bcrypt is slow
                await session.execute(text("""
                    UPDATE users SET password_hash = :hash, must_change_password = true
                    WHERE id = :user_id
                """), {"hash": password_hash, "user_id": row["user_id"]})
            msg = _message(recipient=row["recipient"], name=row["full_name"],
                           position=row["position"], login=row["login"],
                           initial_password=password_to_send)
            await asyncio.to_thread(_deliver, msg)
            await session.execute(text("""
                INSERT INTO audit_log (actor_kind, action, target_type, target_id, payload)
                VALUES ('system', 'welcome_email_sent', 'intake_item', :item,
                        jsonb_build_object('recipient', CAST(:recipient AS text)))
            """), {"item": str(item_id), "recipient": row["recipient"]})
        return "sent", None, password_to_send
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        logger.warning("welcome_email_failed item_id=%s error=%s", item_id, type(exc).__name__)
        return "failed", "Không gửi được email; kiểm tra cấu hình SMTP rồi thử lại", None
