"""Xác thực chứng chỉ hành nghề: OCR, LLM đánh giá, tra cứu nguồn ngoài."""

from pydantic import Field


class CredentialSection:
    # OCR runs in an isolated Python 3.11 environment, with bounded CPU concurrency.
    credential_ocr_python: str | None = None
    credential_ocr_timeout_seconds: int = Field(default=60, ge=5, le=180)
    credential_retention_days: int = Field(default=30, ge=1, le=3650)
    credential_llm_enabled: bool = False
    credential_llm_base_url: str | None = None
    credential_llm_model: str | None = None
    credential_llm_api_key: str = ""
    credential_llm_timeout_seconds: int = Field(default=120, ge=5, le=180)
    # Chỉ dành cho API được cơ quan sở hữu công bố/cấp quyền. Không điền URL request nội bộ của website.
    credential_official_api_url: str | None = None
    credential_official_api_allowed_host: str | None = None
    credential_official_api_token: str = ""
    credential_official_api_permission_confirmed: bool = False
