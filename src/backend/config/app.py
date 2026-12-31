"""App runtime + tổ chức triển khai (single-organization boundary)."""

from typing import Literal

from pydantic import Field


class AppSection:
    app_name: str = "Onboarding Buddy Agent"
    app_env: Literal["development", "production", "test"] = "development"
    app_port: int = Field(default=8000, ge=1, le=65535)
    app_host: str = "0.0.0.0"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: str = "http://localhost:3000"

    # Single-organization deployment boundary for operational knowledge imports.
    operational_organization: str = "BX"
    # Tên gọi của tổ chức, cho chat nói được "bạn đang làm ở đâu". Khác `operational_organization`
    # ở trên: cái đó là khoá kỹ thuật phân vùng tài liệu, cái này là tên người đọc được. Không có
    # tài liệu nội bộ nào chứa tên này, nên chat chỉ biết nó khi deployment khai ở đây.
    operational_organization_name: str = ""
    # Múi giờ của tổ chức. Ngày hiệu lực tài liệu là ngày theo lịch của HR, mà Postgres chạy UTC:
    # không quy đổi thì tài liệu phát hành trước 7h sáng giờ VN "chưa có hiệu lực" tới tận trưa.
    operational_timezone: str = "Asia/Ho_Chi_Minh"
