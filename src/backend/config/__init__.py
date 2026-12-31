"""Config theo feature: mỗi nhóm một file, `Settings` chỉ là composition.

Env var giữ nguyên (flat, không prefix) nên deployment không đổi gì.
Mọi import cũ (`get_settings`, `today_local`, `Settings`, `OPENAI_BASE_URL`)
vẫn từ `backend.config`.
"""

from datetime import date, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.config.app import AppSection
from backend.config.auth import AuthSection
from backend.config.credentials import CredentialSection
from backend.config.database import DatabaseSection
from backend.config.intake import IntakeSection
from backend.config.knowledge import KnowledgeSection
from backend.config.llm import LlmSection
from backend.config.notifications import NotificationSection
from backend.config.pipeline import PipelineSection

OPENAI_BASE_URL = "https://api.openai.com/v1"


class Settings(
    AppSection,
    LlmSection,
    KnowledgeSection,
    IntakeSection,
    CredentialSection,
    NotificationSection,
    DatabaseSection,
    AuthSection,
    PipelineSection,
    BaseSettings,
):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _no_default_secret_in_production(self) -> "Settings":
        if self.app_env == "production" and self.jwt_secret == "dev-only-change-me-insecure-local-secret":
            raise ValueError("JWT_SECRET phải đặt riêng ở production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


def today_local() -> date:
    """Hôm nay theo lịch của tổ chức, không theo UTC của máy chủ.

    Ngày hiệu lực tài liệu là ngày HR chọn trên lịch của họ. So nó với `CURRENT_DATE` của một
    Postgres chạy UTC thì mọi tài liệu phát hành từ 00:00 đến 07:00 giờ Việt Nam bị coi là
    "chưa có hiệu lực" cho tới trưa — bảng vẫn hiện "Đang sử dụng" mà agent không thấy.
    """
    return datetime.now(ZoneInfo(get_settings().operational_timezone)).date()


__all__ = ["OPENAI_BASE_URL", "Settings", "get_settings", "today_local"]
