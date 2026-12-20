# Data Model

All tables are managed via Alembic migrations in `backend/alembic/versions/`.

## Tables

### `staff_profiles`
Stores workforce identity, department assignment, employment status, and access role.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | Integer | Primary key, autoincrement |
| `staff_code` | String(32) | Unique, not null, indexed |
| `full_name` | String(150) | Not null |
| `work_email` | String(255) | Unique, not null, indexed |
| `department` | String(100) | Not null, indexed |
| `job_role` | String(100) | Not null |
| `employment_status` | String(32) | `ACTIVE`, `ON_LEAVE`, `SUSPENDED`, `TERMINATED` |
| `role` | String(32) | `STAFF`, `MANAGER`, `ADMIN` |
| `password_hash` | String(255) | Not null (`scrypt` salted hash) |
| `created_at` | DateTime(tz) | Server default `now()` |
| `updated_at` | DateTime(tz) | Server default `now()`, auto-updated |

### `credential_types`
Defines the organization's credential catalogue and validity rules.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | Integer | Primary key, autoincrement |
| `code` | String(64) | Unique, not null, indexed |
| `name` | String(150) | Unique, not null |
| `category` | String(100) | Not null, indexed |
| `description` | Text | Not null |
| `requires_verification` | Boolean | Not null, default `true` |
| `is_required_for_readiness` | Boolean | Not null, default `true` |
| `validity_period_days` | Integer | Nullable; `CHECK (validity_period_days IS NULL OR validity_period_days > 0)` |
| `requires_expiry_date` | Boolean | Not null, default `true` |
| `is_active` | Boolean | Not null, default `true` |
| `created_at` / `updated_at` | DateTime(tz) | Timestamps |

### `staff_credentials`
Stores individual credential submissions, verification decisions, and private document metadata.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | Integer | Primary key, autoincrement |
| `staff_id` | Integer | FK -> `staff_profiles.id` (`CASCADE`), indexed |
| `credential_type_id` | Integer | FK -> `credential_types.id` (`RESTRICT`), indexed |
| `issue_date` | Date | Not null |
| `expiry_date` | Date | Nullable; `CHECK (expiry_date IS NULL OR expiry_date >= issue_date)` |
| `submission_status` | String(32) | `SUBMITTED` or `RESUBMITTED` |
| `verification_status` | String(32) | `PENDING`, `UNDER_REVIEW`, `VERIFIED`, `REJECTED`, `EXPIRED` |
| `verified_by_id` | Integer | Nullable FK -> `staff_profiles.id` (`SET NULL`) |
| `verified_at` | DateTime(tz) | Nullable |
| `rejection_reason` | Text | Nullable (required on `REJECTED`) |
| `source_document_original_name` | String(255) | Nullable |
| `source_document_storage_key` | String(255) | Nullable (UUID key in `UPLOAD_DIR`) |
| `source_document_content_type` | String(128) | Nullable |
| `source_document_size_bytes` | Integer | Nullable; `CHECK (source_document_size_bytes IS NULL OR source_document_size_bytes >= 0)` |
| `source_document_sha256` | String(64) | Nullable |
| `notes` | Text | Nullable |
| `created_at` / `updated_at` | DateTime(tz) | Timestamps |

**Partial Unique Index**: `uq_active_staff_credential` on `(staff_id, credential_type_id)` where `verification_status IN ('PENDING', 'UNDER_REVIEW', 'VERIFIED')`.

### `audit_logs`
Append-only operational audit trail.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | Integer | Primary key, autoincrement |
| `actor_id` | Integer | Nullable FK -> `staff_profiles.id` (`SET NULL`), indexed |
| `actor_email` | String(255) | Not null |
| `actor_role` | String(32) | Not null |
| `action` | String(100) | Not null, indexed |
| `entity_type` | String(64) | Not null, indexed |
| `entity_id` | String(64) | Not null, indexed |
| `summary` | Text | Not null |
| `details_json` | Text | Nullable JSON metadata |
| `created_at` | DateTime(tz) | Server default `now()`, indexed |

### `revoked_tokens`
Stores revoked JWT `jti` identifiers for explicit sign-out invalidation (`0002_revoked_tokens`).

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | Integer | Primary key, autoincrement |
| `jti` | String(64) | Unique, not null, indexed |
| `staff_id` | Integer | Nullable FK -> `staff_profiles.id` (`CASCADE`), indexed |
| `expires_at` | DateTime(tz) | Not null, indexed |
| `revoked_at` | DateTime(tz) | Server default `now()` |

### `policy_documents`
Registers workforce policy documents, visibility scope, and source attribution (`0003_policy_intelligence`).

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | Integer | Primary key, autoincrement |
| `code` | String(64) | Unique, not null, indexed |
| `title` | String(200) | Not null |
| `category` | String(100) | Not null, indexed |
| `description` | Text | Not null |
| `visibility_scope` | String(32) | `ALL_STAFF`, `DEPARTMENT`, `MANAGERS_ONLY`, `ADMIN_ONLY` |
| `department` | String(100) | Nullable, indexed |
| `source_type` | String(32) | `PUBLIC_ATTRIBUTION`, `INTERNAL_IMPORTED`, `SYNTHETIC_SAMPLE` |
| `source_attribution` / `license_info` | String | Attribution and licensing metadata |

### `policy_versions`
Tracks versioned policy uploads, processing status (`PENDING`, `PROCESSING`, `READY`, `FAILED`), and archival.

- Unique `(document_id, version_number)` and partial unique index `uq_active_policy_version` on `(document_id)` where `status = 'ACTIVE'`.

### `policy_chunks`
Stores extracted page/section chunks, prompt-injection flags, embedding provenance (`embedding_provider`, `embedding_model`, `embedding_dimensions`), 64-dim `embedding` (`Vector(64)`), 384-dim `embedding_semantic` (`Vector(384)` with `HNSW` cosine index on PostgreSQL), `embedding_data` JSON fallback, and PostgreSQL GIN FTS index (`to_tsvector('english', content)`) (`0005_policy_semantic_hybrid`).

### Workforce Operations Tables (`0004_workforce_operations`)

- `shifts`: Staff shift assignments (`shift_date`, timezone-aware `start_at`/`end_at` with `CHECK (end_at > start_at)`, `break_minutes`, `status` in `SCHEDULED | COMPLETED | CANCELLED`).
- `shift_change_requests`: Staff-initiated change/swap requests with partial unique index `uq_pending_shift_change` on `(shift_id)` where `status = 'PENDING'`.
- `leave_types`, `leave_entitlements` (unique `(staff_id, leave_type_id, year)`), and `leave_requests` (`CHECK (end_date >= start_date)` and optional private supporting document metadata).
- `timesheets`: Shift-linked recorded hours (`uq_timesheet_shift` on `shift_id`, `CHECK (actual_end_at > actual_start_at)`, `revision_count`, `SUBMITTED | APPROVED | REJECTED`).
- `notifications`: Recipient-scoped in-app notifications with `dedupe_key` uniqueness and read-state tracking.

### Workforce Assistant Tables (`0006_agent_proposals`)

- `agent_action_proposals`: Stores proposed consequential assistant actions (`proposal_uid` unique, `actor_id` FK to `staff_profiles`, `action_type`, `entity_type`, `entity_id`, `summary`, `payload_json`, `status` in `PROPOSED | CONFIRMED | DECLINED`, `created_at`, `confirmed_at`) so proposals never mutate state without explicit confirmation and cannot be replayed.

### Data Engineering, SCD Type 2 & Analytics Tables (`0007_data_eng_scd2_analytics`)

- `dim_staff_history`: SCD Type 2 dimension for `staff_profiles` organisational attributes (`history_id` surrogate PK, `staff_id` FK, `staff_code` business key, `department`, `job_role`, `employment_status`, `role`, `record_hash`, `effective_from`, `effective_to`, `is_current`, and partial unique index `uq_dim_staff_current` on `(staff_id)` where `is_current` is true).
- `data_import_jobs`: Tracks CSV preview/apply jobs (`import_uid`, `dataset_type`, optional unique `idempotency_key`, `source_checksum`, row counts, `error_report_json`, `status` in `PREVIEWED | APPLIED | FAILED`).
- `etl_runs`: Tracks workforce ETL executions (`run_uid`, `trigger_type`, `status` in `RUNNING | COMPLETED | PARTIAL | FAILED`, `start_date`, `end_date`, `source_records_extracted`, `rows_loaded`, `failed_departments_count`, `error_summary`).
- `analytics_department_daily`: Idempotent daily department analytical snapshots (`UniqueConstraint(snapshot_date, department)`) storing `active_staff_count`, `scheduled_shifts_count`, `covered_shifts_count`, `scheduled_hours`, `recorded_hours`, `overtime_indicator_hours`, `approved_leave_requests_count`, `pending_approvals_count`, `verified_credentials_count`, `ready_staff_count`, nullable `avg_approval_turnaround_hours`, and `etl_run_id`.

### Distributed Authentication Rate Limiting (`0008_login_rate_limits`)

- `auth_rate_limits`: Shared PostgreSQL/SQLite rate-limit table storing SHA-256 `rate_key` (`ip:email` hash, no plaintext PII), `failure_count`, `window_started_at`, and indexed `expires_at` for multi-worker brute-force protection.
