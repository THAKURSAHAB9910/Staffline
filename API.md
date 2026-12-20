# API Documentation

Interactive OpenAPI documentation is served by FastAPI at `/docs` and `/openapi.json`.

All endpoints except `/health` and `/api/auth/login` require a valid `Authorization: Bearer <token>` header.

## Health

- `GET /health` — Returns `{"status": "ok"}`.

## Authentication

- `POST /api/auth/login` — Authenticates active/on-leave staff with `{ "work_email", "password" }` and returns a JWT bearer token plus `StaffSummary`. Rejects `SUSPENDED` and `TERMINATED` accounts (`403 Forbidden`).
- `POST /api/auth/logout` — Revokes the caller's current JWT `jti` in `revoked_tokens` and records `AUTH_LOGOUT` in `audit_logs`.
- `GET /api/auth/me` — Returns the authenticated user's `StaffSummary`.

## Staff Profiles & Readiness

- `GET /api/staff` — Lists staff profiles scoped by role (`ADMIN`: all, `MANAGER`: own department, `STAFF`: self only). Supports `?department=` and `?search=`.
- `POST /api/staff` — Creates a staff profile (`ADMIN` only) and records `STAFF_CREATED` in `audit_logs`.
- `GET /api/staff/{staff_id}` — Returns a single staff profile (owner, department manager, or admin).
- `GET /api/staff/{staff_id}/readiness` — Evaluates credential readiness as of the current server UTC date.

## Credential Catalogue

- `GET /api/catalogue` — Lists active credential types (`?include_inactive=true` for `ADMIN`).
- `POST /api/catalogue` — Creates a credential type (`ADMIN` only) and records `CATALOGUE_CREATED`.
- `PATCH /api/catalogue/{type_id}` — Updates a credential type (`ADMIN` only) and records `CATALOGUE_UPDATED`.

## Staff Credentials & Lifecycle

- `GET /api/credentials` — Lists credentials scoped by role; supports `?staff_id=` and `?status=`.
- `POST /api/credentials` — Submits a new credential for the authenticated user. Always initializes `verification_status` to `PENDING`. Rejects duplicate active submissions with `409 Conflict`.
- `POST /api/credentials/{cred_id}/document` — Uploads multipart evidence (`PDF`, `PNG`, `JPEG`, `TXT`, up to `MAX_UPLOAD_BYTES`) with magic-byte/UTF-8 content validation to private storage for `PENDING`, `REJECTED`, or `EXPIRED` credentials owned by the caller (or `ADMIN`). Replaces and deletes any prior stored file.
- `DELETE /api/credentials/{cred_id}/document` — Removes the private evidence file from `PENDING`, `REJECTED`, or `EXPIRED` credentials (owner or `ADMIN`) and records `CREDENTIAL_DOCUMENT_DELETED`.
- `GET /api/credentials/{cred_id}/document` — Downloads the private evidence file for authorized viewers (owner, department manager, or admin) with `X-Content-Type-Options: nosniff` and `Content-Security-Policy: sandbox`.
- `POST /api/credentials/{cred_id}/resubmit` — Resubmits a `REJECTED` or `EXPIRED` credential owned by the caller, resetting status to `PENDING`.
- `POST /api/credentials/{cred_id}/transition` — Transitions credential status (`PENDING -> UNDER_REVIEW`, `UNDER_REVIEW -> VERIFIED | REJECTED`). Allowed only for `MANAGER` (same department, non-self) or `ADMIN` (non-self). Requires source evidence to verify when `requires_verification` is true, and requires `rejection_reason` when rejecting.

## Audit Trail

- `GET /api/audit` — Lists append-only audit records (`ADMIN`: all; `MANAGER`: department-scoped staff and credential events; `STAFF`: `403 Forbidden`). No update or delete endpoints exist.

## Policy Intelligence

- `GET /api/policies` — Lists authorized policy documents (`?include_archived=true` for `ADMIN`).
- `POST /api/policies` — Registers a policy document (`ADMIN` only).
- `GET /api/policies/{doc_id}` — Returns an authorized policy document and its versions.
- `POST /api/policies/{doc_id}/versions` — Uploads a `PDF` or `TXT` version (`ADMIN` only), archives any prior active version, and runs extraction, chunking, and embedding.
- `POST /api/policies/versions/{version_id}/archive` — Archives an active policy version (`ADMIN` only).
- `POST /api/policies/versions/{version_id}/reprocess` — Re-runs extraction, chunking, and embedding (`ADMIN` only).
- `GET /api/policies/versions/{version_id}/document` — Downloads the private policy source file for authorized users.
- `GET /api/policies/provider-status` — Returns configured embedding and LLM provider/model metadata without exposing secrets (`ADMIN` only).
- `POST /api/policies/reindex` — Reindexes active policy versions for the configured embedding provider/model without deactivating working versions on failure (`ADMIN` only).
- `POST /api/policies/query` — Runs permission-filtered hybrid retrieval (semantic + lexical RRF) over `ACTIVE` + `READY` policies matching the active embedding model and returns `ANSWERED`, `CONFLICTING_EVIDENCE`, or `INSUFFICIENT_EVIDENCE` with `generation_mode` (`llm_grounded` or `deterministic_grounded`), optional `fallback_reason`, and citations.

## Workforce Scheduling & Shift Changes

- `GET /api/schedules/shifts`, `POST /api/schedules/shifts`, `GET /api/schedules/shifts/{id}`, `PATCH /api/schedules/shifts/{id}`, `POST /api/schedules/shifts/{id}/cancel`
- `GET /api/schedules/shift-changes`, `POST /api/schedules/shift-changes`, `POST /api/schedules/shift-changes/{id}/decision`, `POST /api/schedules/shift-changes/{id}/cancel`

## Leave Management

- `GET /api/leave/types`, `POST /api/leave/types`, `POST /api/leave/entitlements`, `GET /api/leave/balances/{staff_id}`
- `GET /api/leave/requests`, `POST /api/leave/requests`, `POST /api/leave/requests/{id}/document`, `GET /api/leave/requests/{id}/document`, `POST /api/leave/requests/{id}/decision`, `POST /api/leave/requests/{id}/cancel`

## Timesheets, Notifications & Dashboards

- `GET /api/timesheets`, `POST /api/timesheets`, `POST /api/timesheets/{id}/resubmit`, `POST /api/timesheets/{id}/decision`
- `GET /api/notifications`, `POST /api/notifications/{id}/read`, `POST /api/notifications/read-all`
- `GET /api/dashboard/staff`, `GET /api/dashboard/manager`

## Workforce Assistant

- `GET /api/assistant/workspace`: Returns the server-verified role-wise Copilot workspace (`STAFF` -> Employee, `MANAGER` -> Department Manager, `ADMIN` -> Administrator), omitting unauthorized tools and workflows, and including role-tailored suggested questions, KPIs, and alerts.
- `GET /api/assistant/tools`: Lists registered assistant tools with role-based `authorized` flags for the current user.
- `POST /api/assistant/query`: Executes one of four bounded workflows (`policy_assistant`, `staff_self_service`, `manager_decision_support` [Manager/Admin only], `workforce_operations`) with at most 3 server-authorized tool calls (`TOOL_TIMEOUT_SECONDS = 5.0`), returning `generation_mode` (`llm_grounded` or `deterministic_grounded`), verified tool outputs, policy citations, and optional `proposed_action`.
- `POST /api/assistant/proposals/{proposal_uid}/confirm`: Explicitly confirms or declines a pending `AgentActionProposal` (`MARK_ALL_NOTIFICATIONS_READ` or `APPROVE_SHIFT_CHANGE`), revalidating actor ownership, role/department permissions, and current record state (`409` on replay).

## Data Engineering & Workforce Analytics

- `GET /api/data-engineering/contracts`: Lists explicit Pydantic CSV data contracts (`STAFF_PROFILES`, `SHIFTS`), required/optional fields, uniqueness keys, and compatibility rules (Manager/Admin).
- `POST /api/data-engineering/imports/preview`, `POST /api/data-engineering/imports/apply`, `GET /api/data-engineering/imports`: Admin-only CSV preview, validation, idempotent apply (`idempotency_key`), row-level error reporting, and import history.
- `POST /api/data-engineering/etl/run`, `GET /api/data-engineering/etl/runs`: Admin-triggered daily department ETL (`MANUAL`) and run history (`Admin`/`Manager`).
- `GET /api/analytics/overview`: Department-scoped live operational counts and historical ETL analytical metrics with date-range filtering, missing-data (`null`) vs zero distinction, data freshness, and metric definitions (`Manager` scoped to own department; `Admin` all/filtered; `Staff` `403`).
- `GET /api/analytics/history/staff`: SCD Type 2 `dim_staff_history` records with optional `as_of` point-in-time reconstruction (`Manager` scoped to own department; `Admin` all/filtered).
- `GET /api/analytics/export`: Permission-checked CSV export of daily department analytics with formula-injection neutralization (`Manager` scoped to own department; `Admin` all/filtered).
- `POST /api/data-engineering/forms/preview`, `POST /api/data-engineering/forms/apply`: Admin-only flexible tabular ingestion supporting `.csv`, `.tsv`, `.txt`, `.xlsx`, `.json`, and `.ndjson` (stream-bounded to `10 MB` and `5,000` rows per import, with multi-encoding/delimiter detection, public HRSA/CMS and arbitrary-schema normalization, batch persistence, and manual row overrides before applying).
- `PATCH /api/staff/{staff_id}`: Admin-only staff attribute update (`full_name`, `department`, `job_role`, `employment_status`, `role`) with automatic SCD Type 2 dimension transition and `STAFF_UPDATED` audit logging.

## Workforce Risk Radar & What-If Simulator

- `GET /api/risk-radar/findings`: Deterministic operational risk findings (expiring credentials, leave/shift overlaps, unready staff scheduled, coverage shortages, approval bottlenecks, missing entitlements) scoped by department (`Manager`/`Admin`).
- `GET /api/risk-radar/readiness-score`: Explainable weighted department readiness score (`0–100`) with methodology, contributing factors, and missing-data indicators (`Manager`/`Admin`).
- `GET /api/risk-radar/brief`: Department-scoped Daily Workforce Brief (`Manager`/`Admin`).
- `POST /api/risk-radar/simulate`: Read-only isolated What-If simulation (`STAFF_UNAVAILABLE`, `CONCURRENT_LEAVE`, `CREDENTIAL_EXPIRED`, `SHIFT_TIME_CHANGE`, `CAPACITY_REDUCTION`) returning before/after readiness, impacted shifts, and constraint-checked feasible replacements (`Manager`/`Admin`).
