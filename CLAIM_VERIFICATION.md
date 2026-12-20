# Claim Verification

All claims below reflect checks directly executed either locally or in GitHub Actions CI.

## Verified GitHub Actions CI Run (Prior `d27ea82`)

- **Repository**: `https://github.com/THAKURSAHAB9910/Staffline`
- **Commit SHA**: `d27ea8251f824c243c6f3f35526590fa149402a2` (`main`)
- **CI Run URL**: `https://github.com/THAKURSAHAB9910/Staffline/actions/runs/50629557691`
- **Result**: `completed` / `success` (`backend`: `18 passed, 2 warnings in 3.52s` against `pgvector/pgvector:pg16`; `frontend-and-e2e`: `2 passed (2.0s)`; `docker`: config, builds, non-root `staffline`, `0700` uploads passed).

## Local Verification of Workforce Operations (Uncommitted Working Tree)

- **Alembic & Seed (SQLite)**: `alembic upgrade head` -> `downgrade base` -> `upgrade head` (`0001_initial_schema` -> `0002_revoked_tokens` -> `0003_policy_intelligence` -> `0004_workforce_operations`) and `python -m app.seed` exited `0`.
- **Backend Ruff**: `ruff check app tests` (`All checks passed!`), `ruff format --check app tests` (`38 files already formatted`).
- **Backend Pytest (SQLite)**: `20 passed, 3 skipped, 3 warnings in 17.03s` (the 3 skipped tests are `test_postgres_concurrency.py`, which require `TEST_DATABASE_URL` pointing to PostgreSQL).
- **Frontend**: `npx tsc --noEmit` (exit `0`), `npm run lint` (`No ESLint warnings or errors`), `npm run build` (exit `0`, 16 routes).
- **Playwright E2E (SQLite + local `uvicorn` + `next start`)**: `3 passed (4.9s)` (`credential-workflow.spec.ts`, `policy-workflow.spec.ts`, `workforce-operations.spec.ts`).
- **Not yet run in CI**: Workforce Operations (`0004_workforce_operations` and `test_postgres_concurrent_shift_change_approvals_serialized`) has not yet been committed or pushed to GitHub Actions.
