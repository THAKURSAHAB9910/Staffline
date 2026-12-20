from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import (
    CredentialStatus,
    EmploymentStatus,
    PolicyProcessingStatus,
    PolicySourceType,
    PolicyVersionStatus,
    PolicyVisibilityScope,
    StaffRole,
)


class LoginRequest(BaseModel):
    work_email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)


class StaffSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    staff_code: str
    full_name: str
    work_email: str
    department: str
    job_role: str
    employment_status: EmploymentStatus
    role: StaffRole
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: StaffSummary


class StaffCreate(BaseModel):
    staff_code: str = Field(min_length=2, max_length=32)
    full_name: str = Field(min_length=2, max_length=150)
    work_email: str = Field(min_length=5, max_length=255)
    department: str = Field(min_length=2, max_length=100)
    job_role: str = Field(min_length=2, max_length=100)
    employment_status: EmploymentStatus = EmploymentStatus.ACTIVE
    role: StaffRole = StaffRole.STAFF
    password: str = Field(min_length=8, max_length=200)

    @field_validator("work_email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
            raise ValueError("work_email must be a valid email address.")
        return cleaned


class CredentialTypeBase(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z0-9_]+$")
    name: str = Field(min_length=2, max_length=150)
    category: str = Field(min_length=2, max_length=100)
    description: str = Field(min_length=5, max_length=2000)
    requires_verification: bool = True
    is_required_for_readiness: bool = True
    validity_period_days: int | None = Field(default=None, gt=0, le=36500)
    requires_expiry_date: bool = True
    is_active: bool = True


class CredentialTypeCreate(CredentialTypeBase):
    pass


class CredentialTypeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    category: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, min_length=5, max_length=2000)
    requires_verification: bool | None = None
    is_required_for_readiness: bool | None = None
    validity_period_days: int | None = Field(default=None, gt=0, le=36500)
    requires_expiry_date: bool | None = None
    is_active: bool | None = None


class CredentialTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    category: str
    description: str
    requires_verification: bool
    is_required_for_readiness: bool
    validity_period_days: int | None
    requires_expiry_date: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class StaffCredentialSubmit(BaseModel):
    credential_type_id: int = Field(gt=0)
    issue_date: date
    expiry_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_dates(self) -> "StaffCredentialSubmit":
        if self.expiry_date is not None and self.expiry_date < self.issue_date:
            raise ValueError("expiry_date cannot be earlier than issue_date.")
        return self


class StaffCredentialResubmit(BaseModel):
    issue_date: date
    expiry_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_dates(self) -> "StaffCredentialResubmit":
        if self.expiry_date is not None and self.expiry_date < self.issue_date:
            raise ValueError("expiry_date cannot be earlier than issue_date.")
        return self


class CredentialTransitionRequest(BaseModel):
    target_status: CredentialStatus
    rejection_reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_rejection_reason(self) -> "CredentialTransitionRequest":
        if self.target_status == CredentialStatus.REJECTED:
            cleaned = (self.rejection_reason or "").strip()
            if len(cleaned) < 10:
                raise ValueError(
                    "rejection_reason must be at least 10 characters when rejecting a credential."
                )
        return self


class StaffCredentialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    staff_id: int
    staff_name: str
    staff_code: str
    staff_department: str
    credential_type_id: int
    credential_type_code: str
    credential_type_name: str
    credential_category: str
    requires_verification: bool
    issue_date: date
    expiry_date: date | None
    submission_status: str
    verification_status: CredentialStatus
    effective_status: CredentialStatus
    verified_by_id: int | None
    verified_by_name: str | None
    verified_at: datetime | None
    rejection_reason: str | None
    has_source_document: bool
    source_document_original_name: str | None
    source_document_content_type: str | None
    source_document_size_bytes: int | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ReadinessItemOut(BaseModel):
    credential_type_id: int
    credential_type_code: str
    credential_type_name: str
    category: str
    is_required: bool
    requires_verification: bool
    state: Literal["VERIFIED", "PENDING", "UNDER_REVIEW", "REJECTED", "EXPIRED", "MISSING"]
    needs_attention: bool
    reason: str
    credential_id: int | None = None
    expiry_date: date | None = None


class StaffReadinessOut(BaseModel):
    staff_id: int
    staff_code: str
    full_name: str
    department: str
    overall_status: Literal["READY", "ACTION_REQUIRED"]
    as_of_date: date
    verified_required_count: int
    total_required_count: int
    pending_count: int
    rejected_count: int
    expired_count: int
    missing_count: int
    items: list[ReadinessItemOut]
    attention_items: list[ReadinessItemOut]


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: int | None
    actor_email: str
    actor_role: str
    action: str
    entity_type: str
    entity_id: str
    summary: str
    details_json: str | None
    created_at: datetime


class PolicyDocumentCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z0-9_-]+$")
    title: str = Field(min_length=3, max_length=200)
    category: str = Field(min_length=2, max_length=100)
    description: str = Field(min_length=5, max_length=2000)
    visibility_scope: PolicyVisibilityScope = PolicyVisibilityScope.ALL_STAFF
    department: str | None = Field(default=None, max_length=100)
    source_type: PolicySourceType = PolicySourceType.INTERNAL_IMPORTED
    source_attribution: str | None = Field(default=None, max_length=500)
    license_info: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_department_scope(self) -> "PolicyDocumentCreate":
        if self.visibility_scope == PolicyVisibilityScope.DEPARTMENT:
            if not self.department or not self.department.strip():
                raise ValueError("department is required when visibility_scope is DEPARTMENT.")
        return self


class PolicyVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    version_number: int
    status: PolicyVersionStatus
    processing_status: PolicyProcessingStatus
    processing_error: str | None
    chunk_count: int
    source_document_original_name: str | None
    source_document_content_type: str | None
    source_document_size_bytes: int | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PolicyDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    title: str
    category: str
    description: str
    visibility_scope: PolicyVisibilityScope
    department: str | None
    source_type: PolicySourceType
    source_attribution: str | None
    license_info: str | None
    active_version: PolicyVersionOut | None = None
    versions: list[PolicyVersionOut] = []
    created_at: datetime
    updated_at: datetime


class PolicyQueryRequest(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=4, ge=1, le=10)


class PolicyCitationOut(BaseModel):
    document_id: int
    document_code: str
    document_title: str
    version_number: int
    page_number: int
    section_title: str | None
    chunk_id: int
    excerpt: str
    source_type: PolicySourceType
    source_attribution: str | None
    license_info: str | None
    score: float


class PolicyQueryResponse(BaseModel):
    query: str
    status: Literal["ANSWERED", "INSUFFICIENT_EVIDENCE"]
    generation_mode: str
    answer: str
    citations: list[PolicyCitationOut]
    injection_filtered_count: int
