"""Nhập lô Excel + CV (PRD M2)."""

from pydantic import Field


class IntakeSection:
    intake_concurrency: int = Field(default=5, ge=1, le=50)  # số dòng gọi LLM song song
    intake_max_file_bytes: int = Field(default=5 * 1024 * 1024, ge=1)
    intake_max_cvs: int = Field(default=100, ge=1)
    cv_ocr_enabled: bool = True
    cv_ocr_languages: str = "vie+eng"
    cv_max_pages: int = Field(default=10, ge=1, le=50)
    cv_max_pixels: int = Field(default=16_000_000, ge=1_000_000, le=40_000_000)
    cv_read_timeout_seconds: int = Field(default=120, ge=5, le=600)
    cv_ocr_page_timeout_seconds: int = Field(default=30, ge=1, le=120)
    cv_ocr_min_confidence: float = Field(default=70, ge=0, le=100)
