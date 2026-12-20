# Test Strategy

## Objectives

Verify backend authorization boundaries, state-machine invariants, server-side expiry and readiness logic, database constraints, Alembic migrations, API validation, and the end-to-end UI workflow.

## Test Layers

### 1. Backend Integration & Unit Suite (`backend/tests/`)
Executed with `pytest -v` using isolated temporary databases and upload directories per test:

- `test_auth_rbac.py`:
  - Staff ownership and cross-user access denial (`403 Forbidden`).
  - Manager department isolation (`Emergency` vs `ICU`), denial of self-review, and denial of staff reviewing credentials.
  - Administrator-only credential catalogue creation and updates.
- `test_lifecycle_readiness.py`:
  - Invalid state transitions (`PENDING -> VERIFIED`, `REJECTED -> VERIFIED`), missing evidence verification block (`422`), missing rejection reason (`422`), and resubmission reset (`REJECTED -> PENDING`).
  - Boundary-date expiry evaluation (`expiry_date == as_of_date` valid; `expiry_date < as_of_date` expired).
  - Readiness calculation ensuring `ACTION_REQUIRED` whenever required credentials are missing, unverified, lacking evidence, rejected, or expired.
  - Duplicate active submission rejection (`409 Conflict`).
- `test_constraints_migrations.py`:
  - Alembic `upgrade head` and `downgrade base` execution.
  - Database `CheckConstraint` enforcement (`validity_period_days > 0`, `expiry_date >= issue_date`) and partial unique index (`uq_active_staff_credential`) enforcement.
- `test_api_validation_audit.py`:
  - Audit record creation across submission, document upload, review start, and verification; `403` for staff reading `/api/audit`; `405` on `DELETE /api/audit`.
  - Unauthenticated access (`401`), bad login (`401`), Pydantic date validation (`422`), unsupported upload MIME type (`400`), and empty file upload (`400`).

### 2. Frontend Static Checks (`frontend/`)
- `npx tsc --noEmit` — strict TypeScript typechecking.
- `npm run build` — production Next.js App Router compilation.

### 3. End-to-End Browser Workflow (`frontend/tests/e2e/credential-workflow.spec.ts`)
Executed with Playwright against running backend and frontend servers:
- Staff member signs in, views readiness overview, submits a new credential with an uploaded evidence file, and confirms `PENDING` status.
- Department manager signs in, opens the Review Queue, begins review (`UNDER_REVIEW`), verifies the credential (`VERIFIED`), and confirms `CREDENTIAL_VERIFIED` appears in the Audit Trail.

## CI Execution

`.github/workflows/ci.yml` runs three jobs on `push` and `pull_request` to `main`:
1. `backend`: Ruff lint/format, Alembic `upgrade head` -> `downgrade base` -> `upgrade head`, an explicit non-skipping gate on `tests/test_postgres_concurrency.py` (4 PostgreSQL concurrency tests, `skipped == 0`), and `pytest -v` against a `pgvector/pgvector:pg16` service container.
2. `frontend-and-e2e`: PostgreSQL 16 migration and synthetic seeding, `tsc --noEmit`, `npm run lint`, `npm run build`, and `npx playwright test` against live `uvicorn` and `next start` servers.
3. `docker`: `docker compose config -q`, `docker build` for backend and frontend images, non-root `staffline` user verification, and `/var/lib/staffline/uploads` `0700` permission verification.
4. `test_agent_workflows.py` & `assistant-workflow.spec.ts`: Offline verification of the 4 assistant workflows, 7 registered tools, Pydantic argument validation, staff/department/policy isolation, prompt-injection boundaries, `MAX_TOOL_CALLS = 3` limit, mocked LLM timeout/malformed fallback, explicit proposal confirmation/decline, replay prevention (`409`), and audit records.
5. `test_data_engineering_analytics.py` & `voice-analytics-workflow.spec.ts`: Verification of Web Speech voice start/stop/transcript-edit/playback-stop and no automatic mic activation, Pydantic CSV contracts, preview/apply/rollback/idempotency, flexible CSV auto-categorization & manual overrides, SCD Type 2 transitions and `as_of` reconstruction, ETL partial-failure isolation and idempotency, and department-scoped analytics RBAC.
6. `test_risk_radar_copilot.py` & `risk-radar-copilot.spec.ts`: Verification of Workforce Risk Radar findings and department isolation, explainable Readiness Score, read-only What-If simulation & feasible replacement solver, 10-tool Workforce Copilot RBAC, security headers, login rate limiting (`429`), and CSV formula-safe analytics export.
