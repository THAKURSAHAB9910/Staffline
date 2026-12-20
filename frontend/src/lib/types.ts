export type StaffRole = "STAFF" | "MANAGER" | "ADMIN";
export type EmploymentStatus = "ACTIVE" | "ON_LEAVE" | "SUSPENDED" | "TERMINATED";
export type CredentialStatus = "PENDING" | "UNDER_REVIEW" | "VERIFIED" | "REJECTED" | "EXPIRED";
export type ReadinessState = CredentialStatus | "MISSING";

export interface StaffSummary {
  id: number;
  staff_code: string;
  full_name: string;
  work_email: string;
  department: string;
  job_role: string;
  employment_status: EmploymentStatus;
  role: StaffRole;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  user: StaffSummary;
}

export interface CredentialType {
  id: number;
  code: string;
  name: string;
  category: string;
  description: string;
  requires_verification: boolean;
  is_required_for_readiness: boolean;
  validity_period_days: number | null;
  requires_expiry_date: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface StaffCredential {
  id: number;
  staff_id: number;
  staff_name: string;
  staff_code: string;
  staff_department: string;
  credential_type_id: number;
  credential_type_code: string;
  credential_type_name: string;
  credential_category: string;
  requires_verification: boolean;
  issue_date: string;
  expiry_date: string | null;
  submission_status: string;
  verification_status: CredentialStatus;
  effective_status: CredentialStatus;
  verified_by_id: number | null;
  verified_by_name: string | null;
  verified_at: string | null;
  rejection_reason: string | null;
  has_source_document: boolean;
  source_document_original_name: string | null;
  source_document_content_type: string | null;
  source_document_size_bytes: number | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReadinessItem {
  credential_type_id: number;
  credential_type_code: string;
  credential_type_name: string;
  category: string;
  is_required: boolean;
  requires_verification: boolean;
  state: ReadinessState;
  needs_attention: boolean;
  reason: string;
  credential_id: number | null;
  expiry_date: string | null;
}

export interface StaffReadiness {
  staff_id: number;
  staff_code: string;
  full_name: string;
  department: string;
  overall_status: "READY" | "ACTION_REQUIRED";
  as_of_date: string;
  verified_required_count: number;
  total_required_count: number;
  pending_count: number;
  rejected_count: number;
  expired_count: number;
  missing_count: number;
  items: ReadinessItem[];
  attention_items: ReadinessItem[];
}

export interface AuditLog {
  id: number;
  actor_id: number | null;
  actor_email: string;
  actor_role: string;
  action: string;
  entity_type: string;
  entity_id: string;
  summary: string;
  details_json: string | null;
  created_at: string;
}

export type PolicyVisibilityScope = "ALL_STAFF" | "DEPARTMENT" | "MANAGERS_ONLY" | "ADMIN_ONLY";
export type PolicySourceType = "PUBLIC_ATTRIBUTION" | "INTERNAL_IMPORTED" | "SYNTHETIC_SAMPLE";
export type PolicyVersionStatus = "ACTIVE" | "ARCHIVED";
export type PolicyProcessingStatus = "PENDING" | "PROCESSING" | "READY" | "FAILED";

export interface PolicyVersion {
  id: number;
  document_id: number;
  version_number: number;
  status: PolicyVersionStatus;
  processing_status: PolicyProcessingStatus;
  processing_error: string | null;
  chunk_count: number;
  source_document_original_name: string | null;
  source_document_content_type: string | null;
  source_document_size_bytes: number | null;
  embedding_provider?: string | null;
  embedding_model?: string | null;
  embedding_dimensions?: number | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PolicyDocument {
  id: number;
  code: string;
  title: string;
  category: string;
  description: string;
  visibility_scope: PolicyVisibilityScope;
  department: string | null;
  source_type: PolicySourceType;
  source_attribution: string | null;
  license_info: string | null;
  active_version: PolicyVersion | null;
  versions: PolicyVersion[];
  created_at: string;
  updated_at: string;
}

export interface PolicyCitation {
  document_id: number;
  document_code: string;
  document_title: string;
  version_number: number;
  page_number: number;
  section_title: string | null;
  chunk_id: number;
  excerpt: string;
  source_type: PolicySourceType;
  source_attribution: string | null;
  license_info: string | null;
  score: number;
}

export interface PolicyQueryResponse {
  query: string;
  status: "ANSWERED" | "INSUFFICIENT_EVIDENCE" | "CONFLICTING_EVIDENCE";
  generation_mode: string;
  fallback_reason?: string | null;
  answer: string;
  citations: PolicyCitation[];
  injection_filtered_count: number;
}

export interface PolicyProviderStatus {
  embedding_provider: string;
  embedding_model: string;
  embedding_dimensions: number;
  llm_provider: string;
  llm_model: string;
  llm_configured: boolean;
}

export interface PolicyReindexResponse {
  embedding_provider: string;
  embedding_model: string;
  embedding_dimensions: number;
  reindexed_count: number;
  skipped_count: number;
  failed_count: number;
  failed_version_ids: number[];
}

export type ShiftStatus = "SCHEDULED" | "COMPLETED" | "CANCELLED";
export type RequestDecisionStatus = "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
export type TimesheetStatus = "SUBMITTED" | "APPROVED" | "REJECTED";

export interface Shift {
  id: number;
  staff_id: number;
  staff_code: string;
  staff_name: string;
  department: string;
  role_title: string;
  shift_date: string;
  start_at: string;
  end_at: string;
  break_minutes: number;
  scheduled_minutes: number;
  status: ShiftStatus;
  credential_readiness: string;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ShiftChangeRequest {
  id: number;
  shift_id: number;
  shift_date: string;
  shift_start_at: string;
  shift_end_at: string;
  department: string;
  requester_id: number;
  requester_name: string;
  proposed_replacement_id: number | null;
  proposed_replacement_name: string | null;
  reason: string;
  status: RequestDecisionStatus;
  reviewed_by_id: number | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  review_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface LeaveType {
  id: number;
  code: string;
  name: string;
  description: string;
  requires_document: boolean;
  is_active: boolean;
}

export interface LeaveBalance {
  leave_type_id: number;
  leave_type_code: string;
  leave_type_name: string;
  year: number;
  configured: boolean;
  total_days: number | null;
  used_days: number;
  pending_days: number;
  remaining_days: number | null;
}

export interface LeaveRequest {
  id: number;
  staff_id: number;
  staff_code: string;
  staff_name: string;
  department: string;
  leave_type_id: number;
  leave_type_code: string;
  leave_type_name: string;
  start_date: string;
  end_date: string;
  days_requested: number;
  reason: string;
  status: RequestDecisionStatus;
  has_supporting_document: boolean;
  supporting_doc_original_name: string | null;
  reviewed_by_id: number | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  review_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface Timesheet {
  id: number;
  shift_id: number;
  staff_id: number;
  staff_code: string;
  staff_name: string;
  department: string;
  shift_date: string;
  scheduled_start_at: string;
  scheduled_end_at: string;
  scheduled_minutes: number;
  actual_start_at: string;
  actual_end_at: string;
  break_minutes: number;
  recorded_minutes: number;
  variance_minutes: number;
  notes: string | null;
  status: TimesheetStatus;
  revision_count: number;
  reviewed_by_id: number | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  review_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotificationItem {
  id: number;
  recipient_id: number;
  event_type: string;
  title: string;
  message: string;
  entity_type: string;
  entity_id: string;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface StaffDashboard {
  upcoming_shifts: Shift[];
  pending_shift_changes_count: number;
  pending_leave_count: number;
  approved_leave_upcoming_count: number;
  submitted_timesheets_count: number;
  rejected_timesheets_count: number;
  unread_notifications_count: number;
  credential_readiness_status: string;
}

export interface ManagerDashboard {
  department: string;
  active_staff_count: number;
  upcoming_shifts_count: number;
  pending_shift_changes_count: number;
  pending_leave_requests_count: number;
  submitted_timesheets_count: number;
  pending_credentials_count: number;
  upcoming_leave_overlaps_count: number;
  unread_notifications_count: number;
  historical_approved_leaves_count: number;
  historical_approved_timesheets_count: number;
}

export type AssistantWorkflowType =
  | "policy_assistant"
  | "staff_self_service"
  | "manager_decision_support"
  | "workforce_operations";

export interface AssistantToolInfo {
  name: string;
  description: string;
  authorized: boolean;
}

export interface AssistantToolExecution {
  tool_name: string;
  status: "OK" | "DENIED" | "ERROR";
  summary: string;
  data: Record<string, unknown>;
}

export interface AssistantProposal {
  proposal_uid: string;
  action_type: string;
  summary: string;
  payload: Record<string, unknown>;
  status: string;
}

export interface AssistantCitation {
  document_id?: number;
  document_code?: string;
  document_title?: string;
  version_number?: number;
  page_number?: number | null;
  section_title?: string | null;
  chunk_id?: number;
  excerpt?: string;
  score?: number;
}

export interface AssistantQueryResponse {
  workflow: AssistantWorkflowType;
  status: "ANSWERED" | "INSUFFICIENT_EVIDENCE" | "CONFLICTING_EVIDENCE";
  generation_mode: string;
  fallback_reason: string | null;
  answer: string;
  tools_executed: AssistantToolExecution[];
  citations: AssistantCitation[];
  proposed_action: AssistantProposal | null;
}

export interface AssistantConfirmResponse {
  proposal_uid: string;
  status: string;
  result: Record<string, unknown>;
}

export interface DataContract {
  dataset_type: string;
  version: string;
  required_fields: string[];
  optional_fields: string[];
  uniqueness: string[];
  valid_statuses: string[];
  compatibility_rule: string;
}

export interface DataImportError {
  row: number;
  error: string;
}

export interface DataImportJob {
  import_uid: string;
  dataset_type: string;
  idempotency_key: string | null;
  source_checksum: string;
  filename: string;
  status: string;
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  inserted_rows: number;
  skipped_duplicates: number;
  created_at: string;
  applied_at: string | null;
  errors: DataImportError[];
}

export interface EtlRun {
  run_uid: string;
  trigger_type: string;
  status: string;
  start_date: string;
  end_date: string;
  source_records_extracted: number;
  rows_loaded: number;
  failed_departments_count: number;
  error_summary: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface AnalyticsDailyPoint {
  snapshot_date: string;
  department: string;
  active_staff_count: number;
  scheduled_shifts_count: number;
  covered_shifts_count: number;
  scheduled_hours: number;
  recorded_hours: number;
  overtime_indicator_hours: number;
  approved_leave_requests_count: number;
  pending_approvals_count: number;
  verified_credentials_count: number;
  ready_staff_count: number;
  avg_approval_turnaround_hours: number | null;
}

export interface AnalyticsMetricDefinitions {
  scheduled_hours: string;
  recorded_hours: string;
  overtime_indicator_hours: string;
  shift_coverage_rate: string;
  credential_readiness_rate: string;
  avg_approval_turnaround_hours: string;
}

export interface AnalyticsOverview {
  scope_department: string | null;
  start_date: string;
  end_date: string;
  has_historical_data: boolean;
  last_etl_run_at: string | null;
  last_etl_status: string | null;
  live_active_staff_count: number;
  live_pending_approvals_count: number;
  configured_entitlements_count: number;
  unconfigured_entitlement_staff_count: number;
  total_scheduled_hours: number;
  total_recorded_hours: number;
  total_overtime_indicator_hours: number;
  shift_coverage_rate: number | null;
  credential_readiness_rate: number | null;
  avg_approval_turnaround_hours: number | null;
  daily_series: AnalyticsDailyPoint[];
  metric_definitions: AnalyticsMetricDefinitions;
}

export interface DimStaffHistoryRow {
  history_id: number;
  staff_id: number;
  staff_code: string;
  full_name: string;
  work_email: string;
  department: string;
  job_role: string;
  employment_status: string;
  role: string;
  effective_from: string;
  effective_to: string | null;
  is_current: boolean;
}

export interface GoogleFormPreviewRow {
  row_number: number;
  work_email: string;
  full_name: string;
  staff_code: string;
  department: string;
  job_role: string;
  category: string;
  existing_staff_id: number | null;
  assigned_credentials: string[];
  notes: string | null;
  valid: boolean;
  error: string | null;
}

export interface GoogleFormPreview {
  import_uid: string;
  filename: string;
  status: string;
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  category_summary: Record<string, number>;
  available_credential_codes: string[];
  rows: GoogleFormPreviewRow[];
}

export interface GoogleFormApplyResult {
  import_uid: string;
  status: string;
  total_rows: number;
  new_staff_created: number;
  existing_staff_updated: number;
  credentials_assigned: number;
  skipped_rows: number;
  category_summary: Record<string, number>;
}

export interface RiskFinding {
  finding_id: string;
  category: string;
  classification: string;
  severity: string;
  department: string;
  relevant_dates: string[];
  explanation: string;
  supporting_records: string[];
  policy_citations: Array<{
    document_id?: number;
    document_code?: string;
    document_title?: string;
    version_number?: number;
  }>;
  recommended_action: string;
  requires_manager_approval: boolean;
  resolution_status: string;
}

export interface RiskRadarReport {
  department: string;
  horizon_days: number;
  calculated_at: string;
  total_findings: number;
  high_severity_count: number;
  confirmed_conflicts_count: number;
  findings: RiskFinding[];
}

export interface DepartmentReadinessScore {
  department: string;
  score: number;
  calculated_at: string;
  horizon_days: number;
  methodology: string;
  contributing_factors: Record<string, number>;
  missing_data: string[];
}

export interface DailyWorkforceBrief {
  department: string;
  generated_at: string;
  readiness_score: number;
  critical_risks_count: number;
  confirmed_conflicts_count: number;
  total_findings: number;
  top_findings: RiskFinding[];
  recommended_next_actions: string[];
  missing_data: string[];
}

export type WhatIfScenarioType =
  | "STAFF_UNAVAILABLE"
  | "CONCURRENT_LEAVE"
  | "CREDENTIAL_EXPIRED"
  | "SHIFT_TIME_CHANGE"
  | "CAPACITY_REDUCTION";

export interface WhatIfSimulationResponse {
  scenario_type: WhatIfScenarioType;
  department: string;
  window_start: string;
  window_end: string;
  mutated_production_data: boolean;
  before_summary: {
    readiness_score: number;
    total_shifts: number;
    covered_ready_shifts: number;
  };
  after_summary: {
    projected_readiness_score: number;
    impacted_shifts_count: number;
    projected_covered_ready_shifts: number;
  };
  impacted_shifts: Array<{
    shift_id: number;
    shift_date: string;
    staff_code: string;
    staff_name: string;
    impact: string;
  }>;
  conflicts: string[];
  feasible_alternatives: Array<{
    shift_id: number;
    shift_date: string;
    candidate_staff_id: number;
    candidate_staff_code: string;
    candidate_name: string;
    reason: string;
  }>;
}

export interface AssistantWorkspaceTool {
  name: string;
  title: string;
  description: string;
  category: string;
  permission_scope: "Personal" | "Department" | "Organization";
}

export interface AssistantSuggestedQuestion {
  id: string;
  title: string;
  question: string;
  workflow: AssistantWorkflowType;
  category: string;
}

export interface AssistantWorkspaceMetric {
  label: string;
  value: string;
  tone: "neutral" | "good" | "warn" | "critical";
}

export interface AssistantWorkspaceAlert {
  severity: "HIGH" | "MEDIUM" | "LOW";
  title: string;
  detail: string;
  href: string;
}

export interface AssistantWorkspace {
  role: string;
  role_label: string;
  department: string;
  full_name: string;
  headline: string;
  description: string;
  availability_status: "ready";
  generation_mode: string;
  can_view_risk_radar: boolean;
  can_simulate: boolean;
  workflows: Array<{
    value: AssistantWorkflowType;
    label: string;
    description: string;
  }>;
  authorized_tools: AssistantWorkspaceTool[];
  suggested_questions: AssistantSuggestedQuestion[];
  daily_brief: {
    summary: string;
    metrics: AssistantWorkspaceMetric[];
    alerts: AssistantWorkspaceAlert[];
  };
}
