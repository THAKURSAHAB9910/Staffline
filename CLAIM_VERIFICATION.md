# Claim Verification

All claims below reflect checks directly executed either locally or in GitHub Actions CI.

## Verified GitHub Actions CI Run

- **Repository**: `https://github.com/THAKURSAHAB9910/Staffline`
- **Commit SHA**: `a7483e0e1e20ac820d9e8910ff6857ca85360846` (`main`)
- **CI Run URL**: `https://github.com/THAKURSAHAB9910/Staffline/actions/runs/50550354644`

| Claim | Verification Method | Observed Result | Scope / Conditions |
| --- | --- | --- | --- |
| PostgreSQL 16 Alembic migration `upgrade head` -> `downgrade base` -> `upgrade head` | GitHub Actions `backend` job | Passed | Executed against `postgres:16-alpine` on `ubuntu-latest`. |
| Backend test suite against PostgreSQL 16 (including PostgreSQL concurrency tests) | GitHub Actions `backend` job (`pytest -v`) | **13 passed, 0 skipped** (2 Starlette deprecation warnings) | Executed against `postgres:16-alpine` on `ubuntu-latest`. |
| Backend Ruff lint and format checks | GitHub Actions `backend` job (`ruff check app tests`, `ruff format --check app tests`) | Passed (`All checks passed!`, `26 files already formatted`) | Executed on `ubuntu-latest`. |
| Frontend TypeScript typecheck, ESLint, and Next.js production build | GitHub Actions `frontend-and-e2e` job (`tsc --noEmit`, `npm run lint`, `npm run build`) | Passed (0 errors/warnings, 9 static routes) | Executed on `ubuntu-latest`. |
| End-to-end Playwright workflow against live backend, frontend, and PostgreSQL 16 | GitHub Actions `frontend-and-e2e` job (`npx playwright test`) | **1 passed (2.0s)** | Executed in Chromium against live `uvicorn` + `next start` + `postgres:16-alpine`. |
| Docker Compose configuration validation | GitHub Actions `docker` job (`docker compose config -q`) | Passed | Validated syntax/structure only. |
| Backend and frontend Docker image builds | GitHub Actions `docker` job (`docker build`) | Passed | Built `staffline-backend:ci` and `staffline-frontend:ci`. |
| Non-root container execution and private upload permissions | GitHub Actions `docker` job (`docker run --entrypoint id`, `stat`) | Passed (`staffline` user in both images; `/var/lib/staffline/uploads` mode `0700`) | Verified inside built images. |

## Explicit Limitations

- Full multi-container Docker Compose runtime (`docker compose up`) was not verified end-to-end.
- Local Windows Docker and PostgreSQL 16 execution was unavailable on the development host.
- Two Starlette deprecation warnings were reported in `pytest` (`fastapi/testclient.py:1` and `HTTP_422_UNPROCESSABLE_ENTITY` in `app/routers/credentials.py`).
- No production deployment, security certification, or production-readiness claim is implied.

## Local Verification of Policy Intelligence (Uncommitted Working Tree)

- **Alembic & Seed (SQLite)**: `alembic upgrade head` -> `downgrade base` -> `upgrade head` (`0001_initial_schema` -> `0002_revoked_tokens` -> `0003_policy_intelligence`) and `python -m app.seed` exited `0`.
- **Backend Ruff**: `ruff check app tests` (`All checks passed!`), `ruff format --check app tests` (`30 files already formatted`).
- **Backend Pytest (SQLite)**: `16 passed, 2 skipped, 2 warnings in 6.09s` (the 2 skipped tests are `test_postgres_concurrency.py`, which require `TEST_DATABASE_URL` pointing to PostgreSQL).
- **Synthetic Policy Retrieval Benchmark**: `4/4` synthetic evaluation queries passed in `test_policy_retrieval_evaluation_on_synthetic_benchmark` (2 answerable queries with exact document citation, 1 cross-department restricted query returning `INSUFFICIENT_EVIDENCE`, 1 unsupported query returning `INSUFFICIENT_EVIDENCE`).
- **Frontend**: `npx tsc --noEmit` (exit code `0`), `npm run lint` (`No ESLint warnings or errors`), `npm run build` (exit code `0`, 10 static routes including `/policies`).
- **Playwright E2E (SQLite + local `uvicorn` + `next start`)**: `2 passed (3.8s)` (`credential-workflow.spec.ts` and `policy-workflow.spec.ts`).
- **Not yet run in CI**: Policy Intelligence (`0003_policy_intelligence` with `HNSW` `pgvector` index on `pgvector/pgvector:pg16`) has not been pushed to GitHub Actions because changes are intentionally uncommitted and unpushed.
