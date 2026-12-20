# Architecture

## System Overview

Staffline uses a modular monolith backend (FastAPI) paired with a Next.js TypeScript frontend and a relational database (PostgreSQL in Docker and CI; SQLite supported for local fallback).

```
┌─────────────────────────┐       HTTPS / JSON + Bearer JWT       ┌──────────────────────────┐
│   Next.js Frontend      │ ────────────────────────────────────▶ │   FastAPI Backend        │
│   (React, TypeScript)   │                                       │   - Auth & RBAC          │
│   - Directory & Profile │                                       │   - Lifecycle Service    │
│   - Submission & Review │                                       │   - Readiness Service    │
│   - Catalogue & Audit   │                                       │   - Audit Service        │
└─────────────────────────┘                                       └────────────┬─────────────┘
                                                                               │
                                                      ┌────────────────────────┴────────────────────────┐
                                                      ▼                                                 ▼
                                       ┌─────────────────────────────┐                   ┌─────────────────────────────┐
                                       │  PostgreSQL / SQLAlchemy    │                   │  Private File Storage       │
                                       │  - staff_profiles           │                   │  (UPLOAD_DIR outside web    │
                                       │  - credential_types         │                   │   root; UUID storage keys)  │
                                       │  - staff_credentials        │                   └─────────────────────────────┘
                                       │  - audit_logs               │
                                       └─────────────────────────────┘
```

## Backend Layering

- **Routers (`backend/app/routers/`)**: HTTP request/response handling, Pydantic validation, and dependency-injected authentication/RBAC checks.
- **Security (`backend/app/security.py`)**: `hashlib.scrypt` password hashing, HS256 JWT bearer tokens, role guards, department-scoped manager checks, and self-review prevention.
- **Domain Services (`backend/app/services/`)**:
  - `lifecycle.py`: Enforces valid credential state transitions (`PENDING -> UNDER_REVIEW -> VERIFIED | REJECTED`), requires source evidence when `requires_verification` is enabled, and computes server-side expiry (`expiry_date < as_of_date`).
  - `readiness.py`: Evaluates all active credential types for a staff member and produces explicit `attention_items` and `overall_status` (`READY` vs `ACTION_REQUIRED`).
  - `storage.py`: Validates MIME type and size, computes SHA-256 checksums, writes files to `UPLOAD_DIR` under randomized UUID keys, and prevents path traversal.
  - `audit.py`: Appends immutable `AuditLog` entries inside the caller's database transaction and emits structured JSON application logs without logging file contents.

## Key Architectural Decisions

1. **Server-Authoritative Lifecycle & Readiness**: Clients cannot supply `verification_status`, `verified_by_id`, or `verified_at`. Readiness is computed dynamically on the server against UTC dates.
2. **Private Evidence Storage**: Uploaded documents are never placed inside `frontend/public` or served via static file mounts. Downloads require an authenticated request authorized for the staff owner, their department manager, or an administrator.
3. **Database-Level Invariants**: Uniqueness of active credentials (`PENDING`, `UNDER_REVIEW`, `VERIFIED`) per `(staff_id, credential_type_id)` and active policy versions (`ACTIVE`) per `document_id` are enforced both in service logic and by partial unique indexes (`uq_active_staff_credential`, `uq_active_policy_version`) supported in both PostgreSQL and SQLite.
4. **Policy Intelligence Grounding & Boundaries**:
   - Permission filtering (`ALL_STAFF`, `DEPARTMENT`, `MANAGERS_ONLY`, `ADMIN_ONLY`) and active-version filtering (`status = ACTIVE`, `processing_status = READY`) are applied in the database query before any chunk reaches answer synthesis.
   - `DeterministicHashEmbeddingProvider` provides deterministic 64-dimensional hashed token/bigram vectors for reproducible testing (`pgvector` `vector(64)` + `HNSW` cosine index on PostgreSQL; JSON cosine fallback on SQLite); it does not provide semantic understanding equivalent to a trained embedding model.
   - `DeterministicGroundedGenerator` returns `generation_mode: "deterministic_grounded"` and never represents deterministic grounded output as live AI generation. Pattern-based prompt-injection filtering is defense-in-depth alongside treating retrieved excerpts strictly as untrusted data.
5. **Bounded Agentic Orchestration (`agent_orchestrator.py`)**:
   - Exposes `GET /api/assistant/workspace` to return server-verified role-wise Copilot context (`STAFF` -> Employee, `MANAGER` -> Department Manager, `ADMIN` -> Administrator), omitting unauthorized tools and workflows.
   - Supports four workflows (`policy_assistant`, `staff_self_service`, `manager_decision_support`, `workforce_operations`) bounded to `MAX_TOOL_CALLS = 3` and `TOOL_TIMEOUT_SECONDS = 5.0` across 11 typed Pydantic tools (`get_my_notifications`, `get_my_schedule`, `get_my_leave`, `get_my_timesheets`, `get_authorized_shift_changes`, `get_credential_readiness`, `search_authorized_policies`, `get_manager_approval_summary`, `run_workforce_risk_radar`, `run_what_if_simulation`, `get_recent_audit_history`).
   - Enforces server-side RBAC, staff ownership, and department isolation inside every tool and workflow entrypoint; falls back safely to deterministic routing/synthesis if LLM planning or synthesis times out or returns invalid JSON.
   - Consequential actions (`MARK_ALL_NOTIFICATIONS_READ`, `APPROVE_SHIFT_CHANGE`) are persisted as `AgentActionProposal` records (`0006_agent_proposals`) and require explicit confirmation via `POST /api/assistant/proposals/{proposal_uid}/confirm` with replay protection (`409 Conflict`).
6. **Voice, Data Engineering, SCD Type 2 & Analytics**:
   - `/assistant` integrates browser-native Web Speech APIs (`SpeechRecognition` and `speechSynthesis`) with explicit user-initiated start/stop/cancel/replay controls, editable transcripts, no background recording, and complete text fallback.
   - `data_engineering.py` enforces Pydantic CSV contracts (`STAFF_PROFILES`, `SHIFTS`) with preview-before-apply, idempotency keys, and atomic transaction boundaries, plus an admin-triggered daily ETL (`etl_runs` -> `analytics_department_daily`) with per-department savepoint isolation.
   - `scd2.py` maintains `dim_staff_history` (SCD Type 2) for `staff_profiles` organisational attributes (`department`, `job_role`, `employment_status`, `role`) with partial unique index `uq_dim_staff_current` and `as_of` historical reconstruction.
7. **Workforce Risk Radar, Readiness Score & What-If Simulator**:
   - `risk_radar.py` evaluates authorized operational records using deterministic, testable business rules (`CONFIRMED_CONFLICT`, `POTENTIAL_RISK`, `MISSING_INFORMATION`, `INFORMATIONAL`) and computes an explainable weighted department readiness score (`40%` credential readiness, `30%` ready shift coverage, `15%` leave conflict alignment, `15%` approval hygiene).
   - `simulator.py` runs isolated, read-only What-If scenarios (`STAFF_UNAVAILABLE`, `CONCURRENT_LEAVE`, `CREDENTIAL_EXPIRED`, `SHIFT_TIME_CHANGE`, `CAPACITY_REDUCTION`) using deterministic constraint checking to rank feasible replacements without mutating production data.
   - `agent_orchestrator.py` exposes Risk Radar, What-If Simulation, and Audit History as bounded Copilot tools (`MAX_TOOL_CALLS = 3`), while `main.py` and `auth.py` enforce security headers and login rate limiting.
