import type {
  AnalyticsOverview,
  AssistantConfirmResponse,
  AssistantQueryResponse,
  AssistantToolInfo,
  AssistantWorkspace,
  AssistantWorkflowType,
  AuditLog,
  CredentialStatus,
  CredentialType,
  DailyWorkforceBrief,
  DataContract,
  DataImportJob,
  DepartmentReadinessScore,
  DimStaffHistoryRow,
  EmploymentStatus,
  EtlRun,
  GoogleFormApplyResult,
  GoogleFormPreview,
  RiskRadarReport,
  WhatIfScenarioType,
  WhatIfSimulationResponse,
  LeaveBalance,
  LeaveRequest,
  LeaveType,
  ManagerDashboard,
  NotificationItem,
  PolicyDocument,
  PolicyProviderStatus,
  PolicyQueryResponse,
  PolicyReindexResponse,
  PolicySourceType,
  PolicyVersion,
  PolicyVisibilityScope,
  RequestDecisionStatus,
  Shift,
  ShiftChangeRequest,
  ShiftStatus,
  StaffCredential,
  StaffDashboard,
  StaffReadiness,
  StaffRole,
  StaffSummary,
  Timesheet,
  TimesheetStatus,
  TokenResponse,
} from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem("staffline_token");
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(init.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), 60000) : null;
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      cache: "no-store",
      signal: init.signal ?? controller?.signal,
    });
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") {
      throw new ApiError(504, "Request timed out while waiting for the server.");
    }
    throw err;
  } finally {
    if (timer) clearTimeout(timer);
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") {
        detail = data.detail;
      } else if (Array.isArray(data?.detail)) {
        detail = data.detail.map((d: { msg?: string }) => d.msg || JSON.stringify(d)).join("; ");
      } else if (data?.detail && typeof data.detail === "object") {
        const msg = typeof data.detail.message === "string" ? data.detail.message : detail;
        const firstErr =
          Array.isArray(data.detail.errors) && data.detail.errors[0]
            ? ` (Row ${data.detail.errors[0].row ?? "?"}: ${data.detail.errors[0].error ?? ""})`
            : "";
        detail = `${msg}${firstErr}`;
      }
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(res.status, detail);
  }

  return res.json() as Promise<T>;
}

export const api = {
  login(work_email: string, password: string): Promise<TokenResponse> {
    return request<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ work_email, password }),
    });
  },
  async logout(): Promise<void> {
    const token = getToken();
    if (!token) return;
    await fetch(`${API_BASE}/api/auth/logout`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }).catch(() => undefined);
  },
  me(): Promise<StaffSummary> {
    return request<StaffSummary>("/api/auth/me");
  },
  listStaff(params?: { department?: string; search?: string }): Promise<StaffSummary[]> {
    const qs = new URLSearchParams();
    if (params?.department) qs.set("department", params.department);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<StaffSummary[]>(`/api/staff${suffix}`);
  },
  createStaff(payload: {
    staff_code: string;
    full_name: string;
    work_email: string;
    department: string;
    job_role: string;
    role: StaffRole;
    password: string;
  }): Promise<StaffSummary> {
    return request<StaffSummary>("/api/staff", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  updateStaff(
    staffId: number,
    payload: {
      full_name?: string;
      department?: string;
      job_role?: string;
      role?: StaffRole;
      employment_status?: EmploymentStatus;
    }
  ): Promise<StaffSummary> {
    return request<StaffSummary>(`/api/staff/${staffId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },
  getStaff(staffId: number): Promise<StaffSummary> {
    return request<StaffSummary>(`/api/staff/${staffId}`);
  },
  getStaffReadiness(staffId: number): Promise<StaffReadiness> {
    return request<StaffReadiness>(`/api/staff/${staffId}/readiness`);
  },
  listCatalogue(includeInactive = false): Promise<CredentialType[]> {
    return request<CredentialType[]>(
      `/api/catalogue${includeInactive ? "?include_inactive=true" : ""}`
    );
  },
  createCredentialType(payload: {
    code: string;
    name: string;
    category: string;
    description: string;
    requires_verification: boolean;
    is_required_for_readiness: boolean;
    validity_period_days: number | null;
    requires_expiry_date: boolean;
  }): Promise<CredentialType> {
    return request<CredentialType>("/api/catalogue", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  updateCredentialType(
    typeId: number,
    payload: Partial<
      Pick<
        CredentialType,
        | "name"
        | "category"
        | "description"
        | "requires_verification"
        | "is_required_for_readiness"
        | "validity_period_days"
        | "requires_expiry_date"
        | "is_active"
      >
    >
  ): Promise<CredentialType> {
    return request<CredentialType>(`/api/catalogue/${typeId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },
  listCredentials(params?: { staff_id?: number; status?: CredentialStatus }): Promise<StaffCredential[]> {
    const qs = new URLSearchParams();
    if (params?.staff_id !== undefined) qs.set("staff_id", String(params.staff_id));
    if (params?.status) qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<StaffCredential[]>(`/api/credentials${suffix}`);
  },
  submitCredential(payload: {
    credential_type_id: number;
    issue_date: string;
    expiry_date: string | null;
    notes: string | null;
  }): Promise<StaffCredential> {
    return request<StaffCredential>("/api/credentials", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  resubmitCredential(
    credId: number,
    payload: { issue_date: string; expiry_date: string | null; notes: string | null }
  ): Promise<StaffCredential> {
    return request<StaffCredential>(`/api/credentials/${credId}/resubmit`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  uploadCredentialDocument(credId: number, file: File): Promise<StaffCredential> {
    const form = new FormData();
    form.append("file", file);
    return request<StaffCredential>(`/api/credentials/${credId}/document`, {
      method: "POST",
      body: form,
    });
  },
  async downloadCredentialDocument(credId: number, fallbackName: string): Promise<void> {
    const token = getToken();
    const res = await fetch(`${API_BASE}/api/credentials/${credId}/document`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      throw new ApiError(res.status, `Unable to download document (${res.status}).`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = fallbackName || `credential-${credId}-evidence`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },
  transitionCredential(
    credId: number,
    payload: { target_status: CredentialStatus; rejection_reason?: string }
  ): Promise<StaffCredential> {
    return request<StaffCredential>(`/api/credentials/${credId}/transition`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  listAuditLogs(limit = 100): Promise<AuditLog[]> {
    return request<AuditLog[]>(`/api/audit?limit=${limit}`);
  },
  listPolicies(includeArchived = false): Promise<PolicyDocument[]> {
    return request<PolicyDocument[]>(
      `/api/policies${includeArchived ? "?include_archived=true" : ""}`
    );
  },
  registerPolicy(payload: {
    code: string;
    title: string;
    category: string;
    description: string;
    visibility_scope: PolicyVisibilityScope;
    department: string | null;
    source_type: PolicySourceType;
    source_attribution: string | null;
    license_info: string | null;
  }): Promise<PolicyDocument> {
    return request<PolicyDocument>("/api/policies", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  uploadPolicyVersion(docId: number, file: File): Promise<PolicyVersion> {
    const form = new FormData();
    form.append("file", file);
    return request<PolicyVersion>(`/api/policies/${docId}/versions`, {
      method: "POST",
      body: form,
    });
  },
  archivePolicyVersion(versionId: number): Promise<PolicyVersion> {
    return request<PolicyVersion>(`/api/policies/versions/${versionId}/archive`, {
      method: "POST",
    });
  },
  reprocessPolicyVersion(versionId: number): Promise<PolicyVersion> {
    return request<PolicyVersion>(`/api/policies/versions/${versionId}/reprocess`, {
      method: "POST",
    });
  },
  async downloadPolicyDocument(versionId: number, fallbackName: string): Promise<void> {
    const token = getToken();
    const res = await fetch(`${API_BASE}/api/policies/versions/${versionId}/document`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      throw new ApiError(res.status, `Unable to download policy document (${res.status}).`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = fallbackName || `policy-v${versionId}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },
  queryPolicies(query: string, top_k = 4): Promise<PolicyQueryResponse> {
    return request<PolicyQueryResponse>("/api/policies/query", {
      method: "POST",
      body: JSON.stringify({ query, top_k }),
    });
  },
  getPolicyProviderStatus(): Promise<PolicyProviderStatus> {
    return request<PolicyProviderStatus>("/api/policies/provider-status");
  },
  reindexPolicies(force = false): Promise<PolicyReindexResponse> {
    return request<PolicyReindexResponse>("/api/policies/reindex", {
      method: "POST",
      body: JSON.stringify({ force }),
    });
  },
  listShifts(params?: { status?: ShiftStatus; staff_id?: number }): Promise<Shift[]> {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.staff_id !== undefined) qs.set("staff_id", String(params.staff_id));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<Shift[]>(`/api/schedules/shifts${suffix}`);
  },
  getShift(shiftId: number): Promise<Shift> {
    return request<Shift>(`/api/schedules/shifts/${shiftId}`);
  },
  createShift(payload: {
    staff_id: number;
    department: string;
    role_title: string;
    start_at: string;
    end_at: string;
    break_minutes: number;
    notes: string | null;
  }): Promise<Shift> {
    return request<Shift>("/api/schedules/shifts", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  cancelShift(shiftId: number): Promise<Shift> {
    return request<Shift>(`/api/schedules/shifts/${shiftId}/cancel`, { method: "POST" });
  },
  listShiftChanges(status?: RequestDecisionStatus): Promise<ShiftChangeRequest[]> {
    return request<ShiftChangeRequest[]>(
      `/api/schedules/shift-changes${status ? `?status=${status}` : ""}`
    );
  },
  createShiftChange(payload: {
    shift_id: number;
    proposed_replacement_id: number | null;
    reason: string;
  }): Promise<ShiftChangeRequest> {
    return request<ShiftChangeRequest>("/api/schedules/shift-changes", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  decideShiftChange(
    requestId: number,
    payload: { decision: "APPROVED" | "REJECTED"; review_reason?: string }
  ): Promise<ShiftChangeRequest> {
    return request<ShiftChangeRequest>(`/api/schedules/shift-changes/${requestId}/decision`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  listLeaveTypes(): Promise<LeaveType[]> {
    return request<LeaveType[]>("/api/leave/types");
  },
  getLeaveBalances(staffId: number, year = 2026): Promise<LeaveBalance[]> {
    return request<LeaveBalance[]>(`/api/leave/balances/${staffId}?year=${year}`);
  },
  listLeaveRequests(status?: RequestDecisionStatus): Promise<LeaveRequest[]> {
    return request<LeaveRequest[]>(
      `/api/leave/requests${status ? `?status=${status}` : ""}`
    );
  },
  submitLeaveRequest(payload: {
    leave_type_id: number;
    start_date: string;
    end_date: string;
    reason: string;
  }): Promise<LeaveRequest> {
    return request<LeaveRequest>("/api/leave/requests", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  uploadLeaveDocument(requestId: number, file: File): Promise<LeaveRequest> {
    const form = new FormData();
    form.append("file", file);
    return request<LeaveRequest>(`/api/leave/requests/${requestId}/document`, {
      method: "POST",
      body: form,
    });
  },
  async downloadLeaveDocument(requestId: number, fallbackName: string): Promise<void> {
    const token = getToken();
    const res = await fetch(`${API_BASE}/api/leave/requests/${requestId}/document`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      throw new ApiError(res.status, `Unable to download supporting document (${res.status}).`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = fallbackName || `leave-${requestId}-document`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },
  decideLeaveRequest(
    requestId: number,
    payload: { decision: "APPROVED" | "REJECTED"; review_reason?: string }
  ): Promise<LeaveRequest> {
    return request<LeaveRequest>(`/api/leave/requests/${requestId}/decision`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  cancelLeaveRequest(requestId: number): Promise<LeaveRequest> {
    return request<LeaveRequest>(`/api/leave/requests/${requestId}/cancel`, { method: "POST" });
  },
  listTimesheets(status?: TimesheetStatus): Promise<Timesheet[]> {
    return request<Timesheet[]>(`/api/timesheets${status ? `?status=${status}` : ""}`);
  },
  submitTimesheet(payload: {
    shift_id: number;
    actual_start_at: string;
    actual_end_at: string;
    break_minutes: number;
    notes: string | null;
  }): Promise<Timesheet> {
    return request<Timesheet>("/api/timesheets", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  resubmitTimesheet(
    timesheetId: number,
    payload: {
      actual_start_at: string;
      actual_end_at: string;
      break_minutes: number;
      notes: string | null;
    }
  ): Promise<Timesheet> {
    return request<Timesheet>(`/api/timesheets/${timesheetId}/resubmit`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  decideTimesheet(
    timesheetId: number,
    payload: { decision: "APPROVED" | "REJECTED"; review_reason?: string }
  ): Promise<Timesheet> {
    return request<Timesheet>(`/api/timesheets/${timesheetId}/decision`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  listNotifications(unreadOnly = false): Promise<NotificationItem[]> {
    return request<NotificationItem[]>(
      `/api/notifications${unreadOnly ? "?unread_only=true" : ""}`
    );
  },
  markNotificationRead(id: number): Promise<NotificationItem> {
    return request<NotificationItem>(`/api/notifications/${id}/read`, { method: "POST" });
  },
  markAllNotificationsRead(): Promise<{ marked_read: number }> {
    return request<{ marked_read: number }>("/api/notifications/read-all", { method: "POST" });
  },
  getStaffDashboard(): Promise<StaffDashboard> {
    return request<StaffDashboard>("/api/dashboard/staff");
  },
  getManagerDashboard(): Promise<ManagerDashboard> {
    return request<ManagerDashboard>("/api/dashboard/manager");
  },
  listAssistantTools(): Promise<AssistantToolInfo[]> {
    return request<AssistantToolInfo[]>("/api/assistant/tools");
  },
  queryAssistant(payload: {
    workflow: AssistantWorkflowType;
    query: string;
  }): Promise<AssistantQueryResponse> {
    return request<AssistantQueryResponse>("/api/assistant/query", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  confirmAssistantProposal(
    proposalUid: string,
    confirmed: boolean
  ): Promise<AssistantConfirmResponse> {
    return request<AssistantConfirmResponse>(`/api/assistant/proposals/${proposalUid}/confirm`, {
      method: "POST",
      body: JSON.stringify({ confirmed }),
    });
  },
  getAnalyticsOverview(params?: {
    department?: string;
    start_date?: string;
    end_date?: string;
  }): Promise<AnalyticsOverview> {
    const qs = new URLSearchParams();
    if (params?.department) qs.set("department", params.department);
    if (params?.start_date) qs.set("start_date", params.start_date);
    if (params?.end_date) qs.set("end_date", params.end_date);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<AnalyticsOverview>(`/api/analytics/overview${suffix}`);
  },
  listStaffHistory(department?: string): Promise<DimStaffHistoryRow[]> {
    const qs = department ? `?department=${encodeURIComponent(department)}` : "";
    return request<DimStaffHistoryRow[]>(`/api/analytics/history/staff${qs}`);
  },
  listDataContracts(): Promise<DataContract[]> {
    return request<DataContract[]>("/api/data-engineering/contracts");
  },
  listImportJobs(): Promise<DataImportJob[]> {
    return request<DataImportJob[]>("/api/data-engineering/imports");
  },
  previewCsvImport(payload: {
    dataset_type: "STAFF_PROFILES" | "SHIFTS";
    file: File;
    idempotency_key?: string;
  }): Promise<DataImportJob> {
    const form = new FormData();
    form.append("dataset_type", payload.dataset_type);
    if (payload.idempotency_key) form.append("idempotency_key", payload.idempotency_key);
    form.append("file", payload.file);
    return request<DataImportJob>("/api/data-engineering/imports/preview", {
      method: "POST",
      body: form,
    });
  },
  applyCsvImport(payload: {
    dataset_type: "STAFF_PROFILES" | "SHIFTS";
    file: File;
    idempotency_key?: string;
    allow_partial?: boolean;
  }): Promise<DataImportJob> {
    const form = new FormData();
    form.append("dataset_type", payload.dataset_type);
    if (payload.idempotency_key) form.append("idempotency_key", payload.idempotency_key);
    form.append("allow_partial", payload.allow_partial ? "true" : "false");
    form.append("file", payload.file);
    return request<DataImportJob>("/api/data-engineering/imports/apply", {
      method: "POST",
      body: form,
    });
  },
  listEtlRuns(): Promise<EtlRun[]> {
    return request<EtlRun[]>("/api/data-engineering/etl/runs");
  },
  triggerEtlRun(payload: { start_date: string; end_date: string }): Promise<EtlRun> {
    return request<EtlRun>("/api/data-engineering/etl/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  previewGoogleFormCsv(payload: {
    file: File;
    idempotency_key?: string;
  }): Promise<GoogleFormPreview> {
    const form = new FormData();
    if (payload.idempotency_key) form.append("idempotency_key", payload.idempotency_key);
    form.append("file", payload.file);
    return request<GoogleFormPreview>("/api/data-engineering/forms/preview", {
      method: "POST",
      body: form,
    });
  },
  applyGoogleFormCsv(payload: {
    file: File;
    overrides?: Array<{
      row_number: number;
      category?: string;
      department?: string;
      job_role?: string;
      assigned_credentials?: string[];
      skip?: boolean;
    }>;
    idempotency_key?: string;
  }): Promise<GoogleFormApplyResult> {
    const form = new FormData();
    if (payload.idempotency_key) form.append("idempotency_key", payload.idempotency_key);
    if (payload.overrides) form.append("overrides_json", JSON.stringify(payload.overrides));
    form.append("file", payload.file);
    return request<GoogleFormApplyResult>("/api/data-engineering/forms/apply", {
      method: "POST",
      body: form,
    });
  },
  async downloadAnalyticsCsv(params?: {
    department?: string;
    start_date?: string;
    end_date?: string;
  }): Promise<void> {
    const qs = new URLSearchParams();
    if (params?.department) qs.set("department", params.department);
    if (params?.start_date) qs.set("start_date", params.start_date);
    if (params?.end_date) qs.set("end_date", params.end_date);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const token = getToken();
    const res = await fetch(`${API_BASE}/api/analytics/export${suffix}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      throw new ApiError(res.status, `Unable to export analytics CSV (${res.status}).`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "staffline-analytics.csv";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },
  getRiskRadarFindings(params?: {
    department?: string;
    horizon_days?: number;
  }): Promise<RiskRadarReport> {
    const qs = new URLSearchParams();
    if (params?.department) qs.set("department", params.department);
    if (params?.horizon_days) qs.set("horizon_days", String(params.horizon_days));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<RiskRadarReport>(`/api/risk-radar/findings${suffix}`);
  },
  getDepartmentReadinessScore(params?: {
    department?: string;
    horizon_days?: number;
  }): Promise<DepartmentReadinessScore> {
    const qs = new URLSearchParams();
    if (params?.department) qs.set("department", params.department);
    if (params?.horizon_days) qs.set("horizon_days", String(params.horizon_days));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<DepartmentReadinessScore>(`/api/risk-radar/readiness-score${suffix}`);
  },
  getDailyWorkforceBrief(department?: string): Promise<DailyWorkforceBrief> {
    const qs = department ? `?department=${encodeURIComponent(department)}` : "";
    return request<DailyWorkforceBrief>(`/api/risk-radar/brief${qs}`);
  },
  getAssistantWorkspace(): Promise<AssistantWorkspace> {
    return request<AssistantWorkspace>("/api/assistant/workspace");
  },
  runWhatIfSimulation(payload: {
    scenario_type: WhatIfScenarioType;
    department?: string;
    staff_ids?: number[];
    shift_id?: number;
    start_date?: string;
    end_date?: string;
    capacity_reduction_count?: number;
  }): Promise<WhatIfSimulationResponse> {
    return request<WhatIfSimulationResponse>("/api/risk-radar/simulate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
