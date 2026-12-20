from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import (
    CredentialStatus,
    EmploymentStatus,
    PolicyProcessingStatus,
    PolicySourceType,
    PolicyVersionStatus,
    PolicyVisibilityScope,
    RequestDecisionStatus,
    ShiftStatus,
    StaffRole,
    TimesheetStatus,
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
    embedding_provider: str | None = None
    embedding_model: str | None = None
    embedding_dimensions: int | None = None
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
    status: Literal["ANSWERED", "INSUFFICIENT_EVIDENCE", "CONFLICTING_EVIDENCE"]
    generation_mode: str
    fallback_reason: str | None = None
    answer: str
    citations: list[PolicyCitationOut]
    injection_filtered_count: int


class PolicyReindexRequest(BaseModel):
    document_id: int | None = Field(default=None, gt=0)
    version_id: int | None = Field(default=None, gt=0)
    force: bool = False


class PolicyReindexResponse(BaseModel):
    embedding_provider: str
    embedding_model: str
    embedding_dimensions: int
    reindexed_count: int
    skipped_count: int
    failed_count: int
    failed_version_ids: list[int]


class PolicyProviderStatusOut(BaseModel):
    embedding_provider: str
    embedding_model: str
    embedding_dimensions: int
    llm_provider: str
    llm_model: str
    llm_configured: bool


class ShiftCreate(BaseModel):
    staff_id: int = Field(gt=0)
    department: str = Field(min_length=2, max_length=100)
    role_title: str = Field(min_length=2, max_length=100)
    start_at: datetime
    end_at: datetime
    break_minutes: int = Field(default=30, ge=0, le=360)
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_times(self) -> "ShiftCreate":
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at.")
        return self


class ShiftUpdate(BaseModel):
    staff_id: int | None = Field(default=None, gt=0)
    role_title: str | None = Field(default=None, min_length=2, max_length=100)
    start_at: datetime | None = None
    end_at: datetime | None = None
    break_minutes: int | None = Field(default=None, ge=0, le=360)
    notes: str | None = Field(default=None, max_length=1000)


class ShiftOut(BaseModel):
    id: int
    staff_id: int
    staff_code: str
    staff_name: str
    department: str
    role_title: str
    shift_date: date
    start_at: datetime
    end_at: datetime
    break_minutes: int
    scheduled_minutes: int
    status: ShiftStatus
    credential_readiness: str
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ShiftChangeCreate(BaseModel):
    shift_id: int = Field(gt=0)
    proposed_replacement_id: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=5, max_length=1000)


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    review_reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_reason(self) -> "ApprovalDecisionRequest":
        if self.decision == "REJECTED":
            cleaned = (self.review_reason or "").strip()
            if len(cleaned) < 5:
                raise ValueError("review_reason must be at least 5 characters when rejecting.")
        return self


class ShiftChangeOut(BaseModel):
    id: int
    shift_id: int
    shift_date: date
    shift_start_at: datetime
    shift_end_at: datetime
    department: str
    requester_id: int
    requester_name: str
    proposed_replacement_id: int | None
    proposed_replacement_name: str | None
    reason: str
    status: RequestDecisionStatus
    reviewed_by_id: int | None
    reviewed_by_name: str | None
    reviewed_at: datetime | None
    review_reason: str | None
    created_at: datetime
    updated_at: datetime


class LeaveTypeCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z0-9_-]+$")
    name: str = Field(min_length=2, max_length=150)
    description: str = Field(min_length=5, max_length=1000)
    requires_document: bool = False


class LeaveTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str
    requires_document: bool
    is_active: bool


class LeaveEntitlementSet(BaseModel):
    staff_id: int = Field(gt=0)
    leave_type_id: int = Field(gt=0)
    year: int = Field(ge=2020, le=2100)
    total_days: int = Field(ge=0, le=365)


class LeaveBalanceOut(BaseModel):
    leave_type_id: int
    leave_type_code: str
    leave_type_name: str
    year: int
    configured: bool
    total_days: int | None
    used_days: int
    pending_days: int
    remaining_days: int | None


class LeaveRequestCreate(BaseModel):
    leave_type_id: int = Field(gt=0)
    start_date: date
    end_date: date
    reason: str = Field(min_length=5, max_length=1000)

    @model_validator(mode="after")
    def validate_dates(self) -> "LeaveRequestCreate":
        if self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class LeaveRequestOut(BaseModel):
    id: int
    staff_id: int
    staff_code: str
    staff_name: str
    department: str
    leave_type_id: int
    leave_type_code: str
    leave_type_name: str
    start_date: date
    end_date: date
    days_requested: int
    reason: str
    status: RequestDecisionStatus
    has_supporting_document: bool
    supporting_doc_original_name: str | None
    reviewed_by_id: int | None
    reviewed_by_name: str | None
    reviewed_at: datetime | None
    review_reason: str | None
    created_at: datetime
    updated_at: datetime


class TimesheetSubmit(BaseModel):
    shift_id: int = Field(gt=0)
    actual_start_at: datetime
    actual_end_at: datetime
    break_minutes: int = Field(default=0, ge=0, le=360)
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_times(self) -> "TimesheetSubmit":
        if self.actual_end_at <= self.actual_start_at:
            raise ValueError("actual_end_at must be after actual_start_at.")
        return self


class TimesheetResubmit(BaseModel):
    actual_start_at: datetime
    actual_end_at: datetime
    break_minutes: int = Field(default=0, ge=0, le=360)
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_times(self) -> "TimesheetResubmit":
        if self.actual_end_at <= self.actual_start_at:
            raise ValueError("actual_end_at must be after actual_start_at.")
        return self


class TimesheetOut(BaseModel):
    id: int
    shift_id: int
    staff_id: int
    staff_code: str
    staff_name: str
    department: str
    shift_date: date
    scheduled_start_at: datetime
    scheduled_end_at: datetime
    scheduled_minutes: int
    actual_start_at: datetime
    actual_end_at: datetime
    break_minutes: int
    recorded_minutes: int
    variance_minutes: int
    notes: str | None
    status: TimesheetStatus
    revision_count: int
    reviewed_by_id: int | None
    reviewed_by_name: str | None
    reviewed_at: datetime | None
    review_reason: str | None
    created_at: datetime
    updated_at: datetime


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    recipient_id: int
    event_type: str
    title: str
    message: str
    entity_type: str
    entity_id: str
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class StaffDashboardOut(BaseModel):
    upcoming_shifts: list[ShiftOut]
    pending_shift_changes_count: int
    pending_leave_count: int
    approved_leave_upcoming_count: int
    submitted_timesheets_count: int
    rejected_timesheets_count: int
    unread_notifications_count: int
    credential_readiness_status: str


class ManagerDashboardOut(BaseModel):
    department: str
    active_staff_count: int
    upcoming_shifts_count: int
    pending_shift_changes_count: int
    pending_leave_requests_count: int
    submitted_timesheets_count: int
    pending_credentials_count: int
    upcoming_leave_overlaps_count: int
    unread_notifications_count: int
    historical_approved_leaves_count: int
    historical_approved_timesheets_count: int


class AssistantToolInfoOut(BaseModel):
    name: str
    description: str
    authorized: bool


class AssistantQueryRequest(BaseModel):
    workflow: Literal[
        "policy_assistant",
        "staff_self_service",
        "manager_decision_support",
        "workforce_operations",
    ] = "workforce_operations"
    query: str = Field(min_length=2, max_length=1000)


class AssistantToolExecutionOut(BaseModel):
    tool_name: str
    status: Literal["OK", "DENIED", "ERROR"]
    summary: str
    data: dict[str, Any] = {}


class AssistantProposalOut(BaseModel):
    proposal_uid: str
    action_type: str
    summary: str
    payload: dict[str, Any] = {}
    status: str


class AssistantQueryResponse(BaseModel):
    workflow: str
    status: Literal["ANSWERED", "INSUFFICIENT_EVIDENCE", "CONFLICTING_EVIDENCE"]
    generation_mode: str
    fallback_reason: str | None = None
    answer: str
    tools_executed: list[AssistantToolExecutionOut]
    citations: list[dict[str, Any]]
    proposed_action: AssistantProposalOut | None = None


class AssistantConfirmRequest(BaseModel):
    confirmed: bool = True


class AssistantConfirmResponse(BaseModel):
    proposal_uid: str
    status: str
    result: dict[str, Any]


class StaffUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    department: str | None = Field(default=None, min_length=2, max_length=100)
    job_role: str | None = Field(default=None, min_length=2, max_length=100)
    employment_status: EmploymentStatus | None = None
    role: StaffRole | None = None


class DimStaffHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    history_id: int
    staff_id: int
    staff_code: str
    full_name: str
    work_email: str
    department: str
    job_role: str
    employment_status: str
    role: str
    effective_from: datetime
    effective_to: datetime | None
    is_current: bool


class DataContractOut(BaseModel):
    dataset_type: str
    version: str
    required_fields: list[str]
    optional_fields: list[str]
    uniqueness: list[str]
    valid_statuses: list[str]
    compatibility_rule: str


class DataImportErrorOut(BaseModel):
    row: int
    error: str


class DataImportJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    import_uid: str
    dataset_type: str
    idempotency_key: str | None
    source_checksum: str
    filename: str
    status: str
    total_rows: int
    valid_rows: int
    invalid_rows: int
    inserted_rows: int
    skipped_duplicates: int
    created_at: datetime
    applied_at: datetime | None
    errors: list[DataImportErrorOut] = []


class EtlRunRequest(BaseModel):
    start_date: date
    end_date: date
    simulate_failure_department: str | None = Field(default=None, max_length=100)


class EtlRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_uid: str
    trigger_type: str
    status: str
    start_date: date
    end_date: date
    source_records_extracted: int
    rows_loaded: int
    failed_departments_count: int
    error_summary: str | None
    started_at: datetime
    finished_at: datetime | None


class AnalyticsDailyPointOut(BaseModel):
    snapshot_date: date
    department: str
    active_staff_count: int
    scheduled_shifts_count: int
    covered_shifts_count: int
    scheduled_hours: float
    recorded_hours: float
    overtime_indicator_hours: float
    approved_leave_requests_count: int
    pending_approvals_count: int
    verified_credentials_count: int
    ready_staff_count: int
    avg_approval_turnaround_hours: float | None


class AnalyticsMetricDefinitionsOut(BaseModel):
    scheduled_hours: str
    recorded_hours: str
    overtime_indicator_hours: str
    shift_coverage_rate: str
    credential_readiness_rate: str
    avg_approval_turnaround_hours: str


class AnalyticsOverviewOut(BaseModel):
    scope_department: str | None
    start_date: date
    end_date: date
    has_historical_data: bool
    last_etl_run_at: datetime | None
    last_etl_status: str | None
    live_active_staff_count: int
    live_pending_approvals_count: int
    configured_entitlements_count: int
    unconfigured_entitlement_staff_count: int
    total_scheduled_hours: float
    total_recorded_hours: float
    total_overtime_indicator_hours: float
    shift_coverage_rate: float | None
    credential_readiness_rate: float | None
    avg_approval_turnaround_hours: float | None
    daily_series: list[AnalyticsDailyPointOut]
    metric_definitions: AnalyticsMetricDefinitionsOut


class GoogleFormPreviewRowOut(BaseModel):
    row_number: int
    work_email: str
    full_name: str
    staff_code: str
    department: str
    job_role: str
    category: str
    existing_staff_id: int | None = None
    assigned_credentials: list[str] = []
    notes: str | None = None
    valid: bool = True
    error: str | None = None


class GoogleFormPreviewOut(BaseModel):
    import_uid: str
    filename: str
    status: str
    total_rows: int
    valid_rows: int
    invalid_rows: int
    category_summary: dict[str, int]
    available_credential_codes: list[str]
    rows: list[GoogleFormPreviewRowOut]


class RiskFindingOut(BaseModel):
    finding_id: str
    category: str
    classification: str
    severity: str
    department: str
    relevant_dates: list[str]
    explanation: str
    supporting_records: list[str]
    policy_citations: list[dict[str, Any]]
    recommended_action: str
    requires_manager_approval: bool
    resolution_status: str


class RiskRadarReportOut(BaseModel):
    department: str
    horizon_days: int
    calculated_at: datetime
    total_findings: int
    high_severity_count: int
    confirmed_conflicts_count: int
    findings: list[RiskFindingOut]


class DepartmentReadinessScoreOut(BaseModel):
    department: str
    score: float
    calculated_at: datetime
    horizon_days: int
    methodology: str
    contributing_factors: dict[str, int]
    missing_data: list[str]


class DailyWorkforceBriefOut(BaseModel):
    department: str
    generated_at: datetime
    readiness_score: float
    critical_risks_count: int
    confirmed_conflicts_count: int
    total_findings: int
    top_findings: list[RiskFindingOut]
    recommended_next_actions: list[str]
    missing_data: list[str]


class WhatIfSimulationRequest(BaseModel):
    scenario_type: Literal[
        "STAFF_UNAVAILABLE",
        "CONCURRENT_LEAVE",
        "CREDENTIAL_EXPIRED",
        "SHIFT_TIME_CHANGE",
        "CAPACITY_REDUCTION",
    ]
    department: str | None = Field(default=None, max_length=100)
    staff_ids: list[int] = Field(default_factory=list, max_length=20)
    shift_id: int | None = Field(default=None, gt=0)
    start_date: date | None = None
    end_date: date | None = None
    new_start_at: datetime | None = None
    new_end_at: datetime | None = None
    capacity_reduction_count: int = Field(default=1, ge=1, le=20)


class WhatIfSimulationResponse(BaseModel):
    scenario_type: str
    department: str
    window_start: str
    window_end: str
    mutated_production_data: bool
    before_summary: dict[str, Any]
    after_summary: dict[str, Any]
    impacted_shifts: list[dict[str, Any]]
    conflicts: list[str]
    feasible_alternatives: list[dict[str, Any]]


class GoogleFormApplyOut(BaseModel):
    import_uid: str
    status: str
    total_rows: int
    new_staff_created: int
    existing_staff_updated: int
    credentials_assigned: int
    skipped_rows: int
    category_summary: dict[str, int]


class AssistantWorkspaceToolOut(BaseModel):
    name: str
    title: str
    description: str
    category: str
    permission_scope: Literal["Personal", "Department", "Organization"]


class AssistantSuggestedQuestionOut(BaseModel):
    id: str
    title: str
    question: str
    workflow: Literal[
        "policy_assistant",
        "staff_self_service",
        "manager_decision_support",
        "workforce_operations",
    ]
    category: str


class AssistantWorkspaceMetricOut(BaseModel):
    label: str
    value: str
    tone: Literal["neutral", "good", "warn", "critical"] = "neutral"


class AssistantWorkspaceAlertOut(BaseModel):
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    title: str
    detail: str
    href: str


class AssistantWorkspaceBriefOut(BaseModel):
    summary: str
    metrics: list[AssistantWorkspaceMetricOut]
    alerts: list[AssistantWorkspaceAlertOut]


class AssistantWorkspaceOut(BaseModel):
    role: str
    role_label: str
    department: str
    full_name: str
    headline: str
    description: str
    availability_status: Literal["ready"] = "ready"
    generation_mode: str
    can_view_risk_radar: bool
    can_simulate: bool
    workflows: list[dict[str, str]]
    authorized_tools: list[AssistantWorkspaceToolOut]
    suggested_questions: list[AssistantSuggestedQuestionOut]
    daily_brief: AssistantWorkspaceBriefOut
