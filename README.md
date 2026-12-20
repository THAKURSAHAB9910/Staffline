# Staffline

Staffline is a healthcare workforce workflow automation platform for staff profile management, credential verification, readiness evaluation, role-wise Workforce Copilot assistance, Workforce Risk Radar, and permission-filtered workplace policy search.

## Live Deployments

- **Live Web App (Vercel):** https://frontend-4okc.vercel.app
- **Live Backend API (Render):** https://staffline-api.onrender.com (Health: `/health` · Readiness: `/ready` · OpenAPI Docs: `/docs`)
- **Synthetic Demo Login Accounts** (Password: `StafflineDemo2026!`):
  - **Admin:** `admin@staffline.local`
  - **Department Manager (Emergency):** `manager.ed@staffline.local`
  - **Department Manager (ICU):** `manager.icu@staffline.local`
  - **Staff (Emergency):** `nurse.ed1@staffline.local` / `nurse.ed2@staffline.local`
  - **Staff (ICU):** `tech.icu1@staffline.local`

## Operational Problem

Healthcare organizations track time-sensitive clinical licenses, certifications, and department policies across multiple units. Missing evidence, unverified renewals, or outdated policy versions create operational compliance risk. Staffline enforces server-side verification workflows, department-scoped review permissions, immutable audit trails, and grounded policy retrieval.

Staffline is not a patient-management system, medical diagnosis tool, or autonomous hiring system. Sensitive decisions require authenticated, role-authorized human approval.

## Capabilities

- **Staff Profiles & Directory**: Staff identifiers, work emails, departments, job roles, employment status (`ACTIVE`, `ON_LEAVE`, `SUSPENDED`, `TERMINATED`), and role assignments (`STAFF`, `MANAGER`, `ADMIN`).
- **Credential Catalogue**: Configurable credential types, categories, verification requirements, readiness flags, and validity periods.
- **Credential Lifecycle & Readiness**: Server-enforced state transitions (`PENDING`, `UNDER_REVIEW`, `VERIFIED`, `REJECTED`, `EXPIRED`), private source evidence uploads, resubmission of rejected/expired items, and server-side expiry/readiness evaluation.
- **Policy Intelligence**: Admin-managed policy registration (`PDF`/`TXT`), versioned uploads with automatic archival of superseded active versions, text extraction with page/section metadata, deterministic chunking and vector indexing, permission-filtered retrieval, grounded answers with citations, insufficient-evidence responses, and reprocessing recovery.
- **Workforce Scheduling & Shift Changes**: Department-scoped shift scheduling (including overnight shifts), overlap/leave/inactive-staff validation, credential readiness indicators, and staff-initiated shift-change requests with manager approval.
- **Leave Management**: Leave type configuration, explicitly configured vs unconfigured leave entitlements, leave applications with optional private supporting documents, overlap checks, and manager approval/cancellation.
- **Timesheets**: Shift-linked actual working hours and break recording, scheduled vs recorded variance comparison, rejection/resubmission with revision tracking, and manager approval (without payroll calculation).
- **Dashboards & In-App Notifications**: Database-backed staff and department manager dashboards plus recipient-scoped, deduplicated in-app notifications.
- **Audit Trail**: Append-only operational audit records for credential submissions, evidence uploads, verification decisions, policy operations, workforce approvals, and administrative actions.

## Technology & Architecture

- **Frontend**: Next.js 14, React 18, TypeScript, Tailwind CSS
- **Backend**: Python, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, `pypdf`
- **Database**: PostgreSQL 16 with `pgvector` (`pgvector/pgvector:pg16` in Docker/CI; SQLite fallback supported for local development without Docker)
- **Testing & CI**: Pytest, Ruff, ESLint, Playwright, Docker, GitHub Actions

See [ARCHITECTURE.md](ARCHITECTURE.md), [DATA_MODEL.md](DATA_MODEL.md), and [API.md](API.md) for system design, schema, and endpoint details.

## Setup & Environment Configuration

Copy `.env.example` to `.env` and adjust values as needed (`SECRET_KEY`, `DATABASE_URL`, `UPLOAD_DIR`, `CORS_ORIGINS`, `NEXT_PUBLIC_API_URL`):

### Docker Compose

```bash
cp .env.example .env
docker compose up --build
```

- Frontend: `http://localhost:3000`
- Backend API & OpenAPI docs: `http://localhost:8000/docs`

### Local Development

1. **Backend**:
   ```bash
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   alembic upgrade head
   python -m app.seed
   uvicorn app.main:app --reload --port 8000
   ```
   When `DATABASE_URL` is unset, the backend defaults to `sqlite:///./staffline_local.db` and `./private_uploads`.

2. **Frontend**:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

## Database Migrations & Synthetic Seed Data

- Migrations live in `backend/alembic/versions/` (`0001_initial_schema`, `0002_revoked_tokens`, `0003_policy_intelligence`).
- `python -m app.seed` creates clearly labelled synthetic staff accounts (password: `StafflineDemo2026!`) and sample policy documents (`PUBLIC_ATTRIBUTION` CDC hand-hygiene summary and `SYNTHETIC_SAMPLE` department SOPs):
  - **Administrator**: `admin@staffline.local`
  - **Emergency Manager**: `manager.ed@staffline.local`
  - **ICU Manager**: `manager.icu@staffline.local`
  - **Emergency Staff**: `nurse.ed1@staffline.local`, `nurse.ed2@staffline.local`
  - **ICU Staff**: `tech.icu1@staffline.local`

Do not use real employee or patient data in development or test environments.

## Role & Permission Matrix

| Capability | `STAFF` (Employee) | `MANAGER` (Department) | `ADMIN` (Organization) |
| --- | --- | --- | --- |
| Personal profile, shifts, leave, timesheets, notifications | Own records only | Own + department scope | All departments |
| Credential submission & private evidence upload/download | Own credentials | Own + department staff | All staff |
| Credential, leave, shift-change, timesheet approvals | Denied (`403`) | Department only (no self-approval) | All departments (no self-approval) |
| Policy search & authorized document download | `ALL_STAFF` & own `DEPARTMENT` | + `MANAGERS_ONLY` | All visibility scopes + upload/archive/reindex |
| Workforce Copilot (`/assistant`, `/api/assistant/workspace`) | Personal tools, brief & self-service | + Department Risk Radar, Approvals, What-If | + Organization-wide Risk Radar, Audit, What-If |
| Risk Radar, Analytics, CSV Import & ETL | Denied (`403`) | Department Risk Radar & Analytics | Organization-wide + CSV Import & ETL |
| Credential catalogue & staff creation/role config | Read-only | Read-only | Full management |

## Demo Walkthrough

1. **Employee (`nurse.ed1@staffline.local`)**: Sign in -> view `/dashboard` & `/staff/{id}` readiness -> submit or upload credential evidence -> query `/assistant` (`"What requires my attention today?"`) using text or voice input -> view `/schedule`, `/leave`, `/timesheets`, and `/notifications`.
2. **Manager (`manager.ed@staffline.local`)**: Sign in -> inspect Emergency Risk Radar & Readiness Score on `/dashboard` -> review pending credentials/leave/timesheets/shift swaps on `/reviews` and `/approvals` -> run What-If simulations and Copilot decision support on `/assistant`.
3. **Administrator (`admin@staffline.local`)**: Sign in -> manage credential types (`/catalogue`), staff onboarding & CSV ingestion/ETL (`/analytics`), policy uploads/reindexing (`/policies`), organization-wide Copilot (`/assistant`), and immutable audit history (`/audit`).

## Testing

- **Backend**: `ruff check app tests`, `ruff format --check app tests`, `pytest -v` (in `backend/`).
- **Frontend & E2E**: `npx tsc --noEmit`, `npm run lint`, `npm run build`, `npx playwright test` (in `frontend/`).

See [TEST_STRATEGY.md](TEST_STRATEGY.md) and [CLAIM_VERIFICATION.md](CLAIM_VERIFICATION.md) for test coverage and verified results.

## Security & Privacy Design

- Salted `scrypt` password hashing, HS256 JWT bearer tokens with `jti` revocation (`POST /api/auth/logout`), and enforcement of `SUSPENDED`/`TERMINATED` account blocks.
- Role- and department-scoped authorization on all backend endpoints, including private file downloads and policy retrieval before answer synthesis.
- Private upload storage outside the web root with randomized UUID keys, magic-byte/UTF-8 content inspection, size limits, and `X-Content-Type-Options: nosniff` + `Content-Security-Policy: sandbox` download headers.

## Known Technical Limitations

- By default (when `POLICY_EMBEDDING_PROVIDER=deterministic_hash` and `POLICY_LLM_PROVIDER=deterministic`), policy retrieval and assistant workflows use a 64-dimensional hashed token/bigram baseline and deterministic grounded synthesis (`generation_mode: deterministic_grounded`). Enabling `sentence_transformer` (e.g., `BAAI/bge-small-en-v1.5`, 384-dim) or `openai` providers requires installing `sentence-transformers` or configuring `POLICY_EMBEDDING_API_KEY` / `POLICY_LLM_API_KEY` and running `POST /api/policies/reindex`.
- Pattern-based prompt-injection filtering is defense-in-depth alongside treating retrieved text as untrusted data inside `<untrusted_policy_excerpt>` delimiters.
- Voice input and speech synthesis rely on browser-native Web Speech APIs (`SpeechRecognition` / `speechSynthesis`); unsupported browsers and denied microphone permissions fall back to full text interaction.
- Workforce analytics are ETL-driven daily snapshots (`analytics_department_daily`) rather than real-time streaming analytics, and `overtime_indicator_hours` is an operational hours indicator rather than a payroll calculation.
- Private document persistence supports local disk (`STORAGE_BACKEND=local`) or a private Supabase Storage bucket (`STORAGE_BACKEND=supabase` with `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` on the backend; see [RUNBOOK.md](RUNBOOK.md)). Until `STORAGE_BACKEND=supabase` is configured on Render, Render Free's `/tmp` disk remains ephemeral.
- Login brute-force rate limiting (`POST /api/auth/login`) is backed by the shared database table `auth_rate_limits` (`0008_login_rate_limits`) with fail-closed `503` behavior if the rate-limit store is unavailable.
