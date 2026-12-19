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
