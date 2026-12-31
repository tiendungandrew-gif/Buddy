"""Credential contract v2. Unknown values stay null; actors come from the session."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CredentialFields(Contract):
    license_number: str | None = Field(default=None, max_length=100)
    diploma_number: str | None = Field(default=None, max_length=100)
    issuer: str | None = Field(default=None, max_length=250)
    full_name: str | None = Field(default=None, max_length=200)
    date_of_birth: date | None = None
    identity_document_type: Literal["CMND", "CCCD"] | None = None
    identity_document_number: str | None = Field(default=None, min_length=9, max_length=12, pattern=r"^\d{9,12}$")
    identity_document_issued_on: date | None = None
    identity_document_issuer: str | None = Field(default=None, max_length=250)
    issued_on: date | None = None
    expires_on: date | None = None
    professional_title: str | None = Field(default=None, max_length=200)
    practice_scope: str | None = Field(default=None, max_length=3000)

    @model_validator(mode="after")
    def check_dates(self):
        if self.issued_on and self.expires_on and self.expires_on < self.issued_on:
            raise ValueError("Ngày hết hạn phải sau ngày cấp")
        return self


class CreateDocument(Contract):
    document_type: Literal["KCB_PRACTICE_LICENSE", "LEGACY_KCB_CERTIFICATE", "HMU_UNIVERSITY_DIPLOMA"] = "KCB_PRACTICE_LICENSE"
    is_simulation: bool = False
    checklist_item_id: UUID | None = None


class Versioned(Contract):
    expected_revision: int = Field(ge=0)


class ConfirmExtraction(Versioned):
    fields: CredentialFields
    pages_complete: Literal[True]
    reason: str = Field(min_length=3, max_length=1000)


class LookupRequest(Versioned):
    source_id: Literal["authorized-official-api", "mock-v1", "issuer-confirmation", "medinet-legacy", "medinet-current",
                       "suckhoethudo-hanoi-manual", "hanoi-health-manual", "hmu-diploma-manual", "public-portals-experimental"]


class ManualResult(Versioned):
    lookup_id: UUID
    outcome: Literal["FOUND", "NOT_FOUND", "AMBIGUOUS", "UNAVAILABLE"]
    fields: CredentialFields = Field(default_factory=CredentialFields)
    license_status: Literal["ACTIVE", "SUSPENDED", "REVOKED", "EXPIRED", "UNKNOWN"] = "UNKNOWN"
    status_quote: str | None = Field(default=None, max_length=1000)
    source_url: str | None = Field(default=None, max_length=1500)
    reference: str = Field(min_length=3, max_length=1000)
    observed_at: datetime
    source_updated_at: datetime | None = None
    evidence_ids: list[UUID] = Field(min_length=1, max_length=5)
    note: str = Field(min_length=3, max_length=2000)
    permitted_use_confirmed: Literal[True]

    @model_validator(mode="after")
    def check_result(self):
        if self.observed_at.tzinfo is None or (self.source_updated_at and self.source_updated_at.tzinfo is None):
            raise ValueError("Thời điểm phải có múi giờ")
        if self.source_updated_at and self.source_updated_at > self.observed_at:
            raise ValueError("Ngày cập nhật nguồn không thể sau thời điểm quan sát")
        if self.outcome != "FOUND" and (any(self.fields.model_dump().values()) or self.license_status != "UNKNOWN"):
            raise ValueError("Chỉ FOUND mới được ghi các trường của bản ghi")
        if self.license_status != "UNKNOWN" and not self.status_quote:
            raise ValueError("Cần trích nội dung nguồn cho trạng thái giấy phép")
        if self.outcome == "FOUND" and not ((self.fields.license_number or self.fields.diploma_number)
                                             and self.fields.issuer and self.fields.full_name):
            raise ValueError("FOUND cần số văn bằng/giấy phép, cơ quan và họ tên")
        return self


class ProfileUpdate(Contract):
    expected_version: int = Field(ge=0)
    date_of_birth: date | None = None
    identity_document_type: Literal["CMND", "CCCD"] | None = None
    identity_document_number: str | None = Field(default=None, min_length=9, max_length=12, pattern=r"^\d{9,12}$")
    identity_document_issued_on: date | None = None
    identity_document_issuer: str | None = Field(default=None, max_length=250)
    provenance: Literal["SELF_DECLARED", "HR_CHECKED"]
    reason: str = Field(min_length=3, max_length=1000)


class ProfessionalDecision(Versioned):
    """Human decision for cases the automatic check cannot confirm."""

    comparison_id: UUID
    decision: Literal["ACCEPT_DOCUMENT", "REQUEST_MORE_INFO", "ESCALATE", "REJECT_DOCUMENT"]
    reason: str = Field(min_length=3, max_length=2000)
    identity_check: str | None = Field(default=None, max_length=1500)
    scope_review: str | None = Field(default=None, max_length=1500)
    validity_review: str | None = Field(default=None, max_length=1500)
