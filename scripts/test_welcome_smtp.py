"""Send one UTF-8 diagnostic email: python -m scripts.test_welcome_smtp --to ADDRESS --send."""

import argparse
import sys
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, make_msgid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backend.config import get_settings
from backend.services.notifications.welcome import _deliver


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--to", required=True)
    parser.add_argument("--send", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    message = EmailMessage()
    message["From"] = settings.welcome_smtp_from
    message["To"] = args.to
    message["Subject"] = "[Buddy] Kiểm tra tiếng Việt — email đã sửa mã hóa"
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid()
    message.set_content(
        "Chào bạn,\n\n"
        "Đây là thư kiểm tra tiếng Việt từ Onboarding Buddy.\n"
        "Các dấu tiếng Việt cần hiển thị đúng: Nguyễn, Điều dưỡng, Nhân sự, trúng tuyển.\n\n"
        "Thư này không tạo tài khoản nhân viên và không chứa mật khẩu.\n"
        "Đường dẫn website Buddy sẽ được bổ sung khi triển khai.\n\n"
        "Trân trọng,\nBộ phận Nhân sự\n",
        charset="utf-8",
    )
    decoded = BytesParser(policy=policy.default).parsebytes(message.as_bytes(policy=policy.SMTP))
    assert str(decoded["Subject"]) == str(message["Subject"])
    assert decoded.get_content().replace("\r\n", "\n") == message.get_content()
    if not args.send:
        print("UTF-8 MIME round trip passed. No email sent; use --send to deliver.")
        return
    settings.welcome_smtp_password = settings.welcome_smtp_password.replace(" ", "")
    try:
        _deliver(message)
    except Exception as exc:
        print("Delivery unconfirmed:", type(exc).__name__)
        raise SystemExit(1) from None
    print("SMTP accepted one UTF-8 test email to", args.to)
    print("Message-ID:", message["Message-ID"])


if __name__ == "__main__":
    main()
