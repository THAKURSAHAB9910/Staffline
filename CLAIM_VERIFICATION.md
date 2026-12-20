# Claim Verification

All claims below reflect checks directly executed either locally or in GitHub Actions CI.

## Verified GitHub Actions CI Run (Prior `e4e5644`)

- **Repository**: `https://github.com/THAKURSAHAB9910/Staffline`
- **Commit SHA**: `e4e5644baf50e38cdd55ad570b57d0e4d410b5f9` (`main`)
- **CI Run URL**: `https://github.com/THAKURSAHAB9910/Staffline/actions/runs/50631580211`
- **Result**: `completed` / `success` (`backend`: `23 passed, 3 warnings in 7.36s` against `pgvector/pgvector:pg16`; `frontend-and-e2e`: `3 passed (4.4s)`; `docker`: config, builds, non-root `staffline`, `0700` uploads passed).

## Local Verification of Semantic Hybrid Retrieval & Grounded LLM Upgrade (Uncommitted Working Tree)

- **Alembic & Seed (SQLite)**: `alembic upgrade head` -> `downgrade base` -> `upgrade head` (`0001_initial_schema` -> `0005_policy_semantic_hybrid`) and `python -m app.seed` exited `0`.
- **Backend Ruff**: `ruff check app tests` (`All checks passed!`), `ruff format --check app tests` (`39 files already formatted`).
- **Backend Pytest (SQLite)**: `24 passed, 3 skipped, 3 warnings in 17.73s` (the 3 skipped tests are `test_postgres_concurrency.py`, which require `TEST_DATABASE_URL` pointing to PostgreSQL).
- **Offline Synthetic Policy Evaluation (`test_synthetic_policy_retrieval_and_citation_evaluation_suite`)**: 10 synthetic cases across direct, synonym, department-restricted, manager-only, admin-only, conflicting, prompt-injection, and unanswerable queries passed with `auth_leaks = 0`, `Recall@4 = 1.0`, `MRR >= 0.85`, `nDCG@4 >= 0.85`, `citation_validity = 1.0`, and `abstention_accuracy = 1.0` (mocked HTTP tests for `OpenAIGroundedGenerator` timeout/malformed fallback; live external LLM/model APIs were not called).
- **Frontend**: `npx tsc --noEmit` (exit `0`), `npm run lint` (`No ESLint warnings or errors`), `npm run build` (exit `0`, 18 routes including `/assistant` and `/analytics`).
- **Backend (SQLite + mocked LLM/Storage HTTP)**: `ruff check app tests` & `ruff format --check app tests` (51 files clean), Alembic `upgrade head -> downgrade base -> upgrade head` (`0001`–`0008`) + `python -m app.seed` (passed), `pytest -v` (`38 passed, 4 skipped`, where the 4 skipped are `test_postgres_concurrency.py` when `TEST_DATABASE_URL` is unset).
- **Playwright E2E (SQLite + local `uvicorn` + `next start`, `--workers=1`)**: `7 passed (11.1s)` (`assistant-workflow.spec.ts`, `credential-workflow.spec.ts`, `policy-workflow.spec.ts`, `risk-radar-copilot.spec.ts`, `voice-analytics-workflow.spec.ts` [2 tests], `workforce-operations.spec.ts`).
- **Not yet run in CI or live environment**: `0005_policy_semantic_hybrid`, `0006_agent_proposals`, `0007_data_eng_scd2_analytics`, and `0008_login_rate_limits` have not yet been committed or pushed to GitHub Actions (where `.github/workflows/ci.yml` enforces `skipped == 0` for the 4 PostgreSQL concurrency tests in `tests/test_postgres_concurrency.py`); local Docker/PostgreSQL 16 verification on this Windows host was unavailable, and live Supabase Storage bucket upload/download/delete (`staffline-private-uploads`) remains pending user bucket creation and Render environment configuration.
