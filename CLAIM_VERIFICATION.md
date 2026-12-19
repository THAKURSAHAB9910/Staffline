# Claim Verification

All claims below reflect checks directly executed in this repository after the final code edit.

| Claim | Verification Method | Observed Result | Scope / Conditions |
| --- | --- | --- | --- |
| Alembic schema migrations (`0001_initial_schema`, `0002_revoked_tokens`) upgrade and downgrade cleanly | `pytest -v` (`test_alembic_upgrade_and_downgrade`) and `alembic upgrade head` | Passed | Executed locally against SQLite (PostgreSQL 16 and Docker are not installed on this host; PostgreSQL 16 execution is configured in `.github/workflows/ci.yml` and `docker-compose.yml`). |
| Database constraints & partial unique index prevent invalid dates, non-positive validity, and duplicate active submissions | `pytest -v` (`test_db_check_constraints_and_partial_unique_index`) | Passed | Verified `IntegrityError` on `CHECK` constraints and `uq_active_staff_credential`. |
| Staff ownership, cross-user denial, manager department isolation, self-review block, and admin-only catalogue config | `pytest -v` (`test_auth_rbac.py`) | Passed (3/3 tests) | Verified `403 Forbidden` and `200`/`201` responses via FastAPI `TestClient`. |
| Credential state machine rejects invalid transitions, missing evidence, and missing rejection reasons; supports resubmission | `pytest -v` (`test_invalid_credential_state_transitions_and_missing_evidence`, `test_duplicate_submissions_rejected`) | Passed (2/2 tests) | Verified `409 Conflict` and `422` responses. |
| Server-side expiry boundary and readiness never treat missing/unverified/expired evidence as `READY` | `pytest -v` (`test_expiry_calculation_and_boundary_dates`, `test_readiness_never_reports_ready_with_missing_or_expired`) | Passed (2/2 tests) | Verified exact boundary date (`expiry_date == as_of_date` valid; `expiry_date < as_of_date` expired). |
| Append-only audit trail records actions and blocks staff reads and deletes | `pytest -v` (`test_audit_records_created_and_restricted`, `test_api_validation_and_error_handling`) | Passed (2/2 tests) | Verified `403` for staff, `405` on `DELETE /api/audit`, and upload validation (`400`/`422`). |
| Backend lint & formatting | `ruff check app tests` and `ruff format --check app tests` | Passed (0 errors, 25 files formatted) | Executed in `backend/`. |
| Frontend TypeScript types, ESLint, and Next.js production build | `npx tsc --noEmit`, `npm run lint`, and `npm run build` | Passed (0 errors/warnings, 9 routes built) | Executed in `frontend/`. |
| End-to-end staff submission with evidence and manager review & verification | `npx playwright test` (`tests/e2e/credential-workflow.spec.ts`) | Passed (1/1 test in 4.4s) | Executed in Chromium against local `uvicorn` backend + `next start` frontend using seeded SQLite DB. |

## Environment Limitations

- Docker and PostgreSQL are not installed on the local Windows machine, so live Docker Compose startup and PostgreSQL-specific runtime execution could not be executed locally; both are configured in `docker-compose.yml` and `.github/workflows/ci.yml`.
- Production readiness, security certification, and real-world deployment are not claimed.
