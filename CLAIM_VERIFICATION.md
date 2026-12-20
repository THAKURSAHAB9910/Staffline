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
- **Backend (SQLite + mocked LLM/Storage HTTP)**: `ruff check app tests` & `ruff format --check app tests` (51 files clean), `pytest -v` (`41 passed, 4 skipped`, including HRSA AHRF/HPSA ingestion, semicolon/cp1252 CSV, JSON, Excel `.xlsx`, and full 5,000-row batch ingestion; the 4 skipped are `test_postgres_concurrency.py` when `TEST_DATABASE_URL` is unset).
- **Playwright E2E (SQLite + local `uvicorn` + `next start`, `--workers=1`)**: `8 passed (11.6s)` across all 6 E2E specs.
- **CSV Bounded Capacity Benchmark (Synthetic SQLite)**: Tested `preview_google_form_csv` + `apply_google_form_csv` at `5,000` rows (`262,825` bytes): `0.51s` preview, `13.74s` apply, `9.98 MB` peak traced memory; `MAX_IMPORT_ROWS = 5_000` and chunked `10 MB` upload cap enforced on backend.
- **Public Healthcare Dataset Experiment (MITRE Synthea `synthea_sample_data_csv_latest.zip`, isolated SQLite)**: Imported `283` synthetic healthcare providers (`providers.csv` + `organizations.csv`) through flexible CSV preview (`0.04s`), onboarding + `CLINICAL_LIC` auto-assignment (`1.52s`), `283` `SHIFTS` import (`0.63s`, `0` errors), `run_workforce_etl` (`COMPLETED`, `14` rows loaded), `analyze_workforce_risks` (`291` findings), and `compute_department_readiness_score` (`30.0`), peaking at `5.32 MB` traced RAM.
- **Prior Verified GitHub Actions CI (`13c37dc`, Run #14)**: `https://github.com/THAKURSAHAB9910/Staffline/actions/runs/50656631127` (`backend` `43 passed` on `pgvector:pg16`, concurrency `4 passed, 0 skipped`, `frontend-and-e2e` `8 passed`, `docker` non-root & `0700` passed) and Run #15 (`16692d9`, `3m 4s`) all succeeded.
